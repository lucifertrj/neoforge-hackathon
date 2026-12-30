"""The page viewer and the endpoints the web page uses, on a small PDF made here."""

import pytest
from fpdf import FPDF

from rpa import pages

from .conftest import NOTHING, ScriptedLLM, say
from .test_api import ASK


@pytest.fixture
def pdf(tmp_path):
    doc = FPDF()
    doc.set_font("Helvetica", size=12)
    doc.add_page()
    doc.multi_cell(80, 8, "MemGPT with GPT-4 reaches 92.5% accuracy on deep memory retrieval, well above the baseline.")
    doc.add_page()
    doc.multi_cell(0, 8, "This paragraph is on the second page.")
    path = tmp_path / "data" / "pdf" / "2310.08560.pdf"
    path.parent.mkdir(parents=True, exist_ok=True)
    doc.output(str(path))
    return path


def test_a_quote_over_several_lines_gets_one_mark_a_line(pdf):
    v = pages.view(pdf, 1, "reaches 92.5% accuracy on deep memory retrieval")
    assert v.page == 1 and v.pages == 2 and v.image.startswith("data:image/webp") and len(v.marks) == 2
    assert all(0 <= n <= 1 for m in v.marks for n in m)


def test_a_quote_that_ran_over_is_found_on_the_next_page(pdf):
    assert pages.view(pdf, 1, "paragraph is on the second page").page == 2


def test_an_absent_quote_shows_the_page_without_marks(pdf):
    v = pages.view(pdf, 1, "nothing like this is written here")
    assert v.page == 1 and v.marks == []


def test_page_endpoint(client, box, pdf):
    box.library.root = pdf.parent.parent
    c = client(api_keys="k")
    url, auth = "/v1/papers/2310.08560/pages/1", {"Authorization": "Bearer k"}
    assert c.get(url).status_code == 401
    assert c.get(url, params={"quote": "deep memory retrieval"}, headers=auth).json()["marks"]
    assert c.get("/v1/papers/2310.08560/pages/9", headers=auth).status_code == 422
    for other in ("2501.13956", "..%2F..%2Fetc%2Fpasswd", "nope"):
        assert c.get(f"/v1/papers/{other}/pages/1", headers=auth).status_code == 404


def test_papers_tell_the_map_their_pages_and_sections(client):
    c = client()
    memgpt = c.get("/v1/papers").json()[0]
    assert memgpt["pages"] > 0 and [s["name"] for s in memgpt["sections"]][:2] == ["Abstract", "1 Intro"]
    assert c.get("/v1/papers/2508.19828").json()["pages"] > 0  # opened from arXiv, not indexed
    assert c.get("/v1/papers/1234.56789").status_code == 404


def test_stopping_ends_a_question_before_its_next_step(client):
    c = client(ScriptedLLM(say(), NOTHING), max_concurrent_questions=1)
    llm = c.app.state.assistant.llm
    answer = llm.call

    def stop_first(**kwargs):
        stream_id = next(iter(c.app.state.running))
        assert c.post(f"/v1/ask/{stream_id}/stop").status_code == 204
        return answer(**kwargs)

    llm.call = stop_first
    body = c.post("/v1/ask/stream", json=ASK).text
    assert body.startswith("event: open") and "event: stopped" in body and "event: result" not in body
    llm.call = answer
    assert c.post("/v1/ask", json=ASK).status_code == 200  # its slot is free again


def test_built_files_are_served_and_kept_by_browsers(client):
    c = client()
    page = c.get("/")
    assert (
        page.headers["Cache-Control"] == "no-cache" and "script-src 'self'" in page.headers["Content-Security-Policy"]
    )
    script = page.text.split('src="./')[1].split('"')[0]
    r = c.get(f"/{script}")
    assert r.status_code == 200 and "immutable" in r.headers["Cache-Control"]
    assert c.get("/assets/../../config.py").status_code == 404


def test_a_quote_split_by_a_column_or_a_list_number_is_found_in_pieces():
    page = pages._letters("In contrast, the 1. other column text conversation-centric perspective captures the intent")
    pieces = pages._pieces(
        page, pages._letters("In contrast, the conversation-centric perspective captures the intent")
    )
    assert len(pieces) == 2 and page[slice(*pieces[1])].startswith("conversationcentric")
    assert pages._pieces(page, pages._letters("In contrast, the authors never say anything of this kind")) == []
