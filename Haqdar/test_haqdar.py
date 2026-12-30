from ingest import make_chunks, split_text
from verify import check

S = [{"id": "a", "name": "Scheme A", "level": "Central", "link": "https://example.org/a", "sections": {"Benefits": "word " * 250}}]
C = [{"text": "Scheme A - Benefits: A pension of Rs 500 is paid every month to the farmer."}]

def test_long_page_is_split():
    parts = split_text("word " * 250, 100)
    assert [len(p.split()) for p in parts] == [100, 100, 50]

def test_chunk_keeps_link():
    assert all(c["link"] == "https://example.org/a" for c in make_chunks(S, 100))

def test_supported_claim_is_kept():
    assert check({"claims": [{"text": "x", "source": 1, "quote": "paid every month to the farmer"}]}, C)[1] == 0

def test_claim_without_proof_is_withheld():
    kept, dropped = check({"claims": [{"text": "x", "source": 1, "quote": "paid every week to the student"}]}, C)
    assert kept == [] and dropped == 1
