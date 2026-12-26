import httpx
import pytest

from rpa.arxiv import ArxivClient, ArxivUnavailable, PaperNotAvailable, Throttle, find_ids, normalise_id

FEED = b"""<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom"><entry>
<id>http://arxiv.org/abs/2508.19828v5</id><published>2025-08-27T00:00:00Z</published>
<title>Memory-R1:
  Enhancing Agents</title><summary> We present
 Memory-R1. </summary><author><name>S. Yan</name></author></entry></feed>"""
EMPTY = b'<feed xmlns="http://www.w3.org/2005/Atom"></feed>'


class Clock:
    def __init__(self):
        self.now, self.slept = 0.0, []

    def __call__(self):
        return self.now

    def sleep(self, s):
        self.slept.append(s)
        self.now += s


def client(tmp_path, handler, clock=None):
    clock = clock or Clock()
    return ArxivClient(
        tmp_path,
        http=httpx.Client(transport=httpx.MockTransport(handler)),
        throttle=Throttle(3.0, clock, clock.sleep),
        sleep=clock.sleep,
    )


@pytest.mark.parametrize(
    "text",
    [
        "2310.08560",
        "arXiv:2310.08560v2",
        "https://arxiv.org/abs/2310.08560",
        "https://arxiv.org/pdf/2310.08560v2.pdf",
    ],
)
def test_id_forms_normalise(text):
    assert normalise_id(text) == "2310.08560"


def test_old_style_id():
    assert normalise_id("https://arxiv.org/abs/cs/0112017v1") == "cs/0112017"


@pytest.mark.parametrize("text", ["", "MemGPT", "12.5", "../../etc/passwd"])
def test_non_ids_are_rejected(text):
    with pytest.raises(ValueError):
        normalise_id(text)


def test_find_ids_in_a_question():
    assert find_ids("Compare 2310.08560v2 with arXiv:2504.19413, and 2310.08560.") == ["2310.08560", "2504.19413"]


def test_requests_are_three_seconds_apart(tmp_path):
    clock, times = Clock(), []

    def handler(_):
        times.append(clock.now)
        return httpx.Response(200, content=FEED)

    c = client(tmp_path, handler, clock)
    c.search("alpha")
    c.search("beta")
    assert times[1] - times[0] >= 3


def test_repeat_is_served_from_cache_and_text_is_cleaned(tmp_path):
    calls = []
    c = client(tmp_path, lambda r: calls.append(r) or httpx.Response(200, content=FEED))
    first, second = c.search("memory r1"), c.search("memory r1")
    assert len(calls) == 1 and first == second
    assert first[0].title == "Memory-R1: Enhancing Agents" and first[0].abstract == "We present Memory-R1."


@pytest.mark.parametrize("reply", [httpx.Response(429), httpx.Response(200, content=b"Rate exceeded.")])
def test_rate_limit_backs_off_then_reports(tmp_path, reply):
    clock, calls = Clock(), []
    c = client(tmp_path, lambda r: calls.append(r) or reply, clock)
    with pytest.raises(ArxivUnavailable, match="rate limited"):
        c.search("memory")
    assert len(calls) == 3 and 5 in clock.slept and 10 in clock.slept
    assert not list(tmp_path.glob("*.json")), "a failure must not be cached"


def test_search_widens_when_nothing_matches_every_word(tmp_path):
    queries = []

    def handler(r):
        q = r.url.params["search_query"]
        queries.append(q)
        return httpx.Response(200, content=EMPTY if " AND " in q else FEED)

    assert client(tmp_path, handler).search("reinforcement learning for memory")
    assert queries == [
        "all:reinforcement AND all:learning AND all:memory",
        "all:reinforcement OR all:learning OR all:memory",
    ]


def test_pdf_comes_from_the_bucket_latest_version_first(tmp_path):
    def handler(r):
        if r.url.path.startswith("/storage"):
            return httpx.Response(200, json={"items": [{"name": f"p/2502.12110v{v}.pdf"} for v in (2, 11, 9)]})
        assert r.url.path.endswith("v11.pdf")
        return httpx.Response(200, content=b"%PDF-1.7 x")

    path = client(tmp_path, handler).download_pdf("2502.12110", tmp_path / "pdf")
    assert path.read_bytes().startswith(b"%PDF")


def test_withdrawn_paper_is_reported_not_saved(tmp_path):
    def handler(r):
        if "googleapis" in r.url.host:
            return httpx.Response(200, json={})
        return httpx.Response(200, content=b"<html>withdrawn</html>")

    with pytest.raises(PaperNotAvailable):
        client(tmp_path, handler).download_pdf("2502.12110", tmp_path / "pdf")
    assert not (tmp_path / "pdf").exists()


def test_corrupted_cache_is_refetched(tmp_path):
    calls = []
    c = client(tmp_path, lambda r: calls.append(r) or httpx.Response(200, content=FEED))
    first = c.search("memory r1")
    next(tmp_path.glob("*.json")).write_bytes(b"{")
    assert c.search("memory r1") == first
    assert len(calls) == 2
