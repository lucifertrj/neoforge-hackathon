from handbook_rag.splitter import break_long, page_url, split_page

PAGE = """---
title: "Expenses"
---
## Claims
Submit them.
```
# not a heading
```
### Receipts
Attach them.
"""


def test_heading_path_and_url():
    chunks = split_page(PAGE, "handbook/finance/expenses.md")
    assert [c["heading_path"] for c in chunks] == ["Claims", "Claims > Receipts"]
    assert chunks[0]["title"] == "Expenses"
    assert chunks[1]["url"].endswith("/handbook/finance/expenses/#receipts")
    assert "# not a heading" in chunks[0]["text"]


def test_index_page_url():
    assert page_url("handbook/finance/_index.md") == "https://handbook.gitlab.com/handbook/finance/"


def test_long_text_is_split():
    assert all(len(p) <= 50 for p in break_long("a" * 120 + "\n\nshort", 50))
