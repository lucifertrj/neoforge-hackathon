import re

from .helpers import paper


def paths(p):
    return [s.path for s in p.sections[1:]]


def test_numbering_gives_the_hierarchy():
    p = paper(
        ("h", "Abstract"),
        ("h", "1. Introduction"),
        ("h", "2 Method"),
        ("h", "2.1. Setup"),
        ("h", "2.1.1 Data"),
        ("h", "3 Results"),
    )
    assert paths(p) == [
        "Abstract",
        "1 Introduction",
        "2 Method",
        "2 Method > 2.1 Setup",
        "2 Method > 2.1 Setup > 2.1.1 Data",
        "3 Results",
    ]


def test_stray_heading_stays_inside_its_section():
    p = paper(
        ("h", "1 Intro"),
        ("h", "2 Method"),
        ("h", "2.2 Queue Manager"),
        ("p", "before"),
        ("h", "LLM Finite Context Window (e.g. 8k tokens)"),
        ("p", "after"),
        ("h", "2.3 Executor"),
    )
    assert paths(p)[3] == "2 Method > 2.2 Queue Manager > LLM Finite Context Window (e.g. 8k tokens)"
    assert paths(p)[4] == "2 Method > 2.3 Executor"


def test_list_item_taken_for_a_heading_does_not_restart_the_numbering():
    p = paper(("h", "1 A"), ("h", "2 B"), ("h", "3 C"), ("h", "4 D"), ("h", "1. Ask the user"), ("h", "5 E"))
    assert paths(p)[-2:] == ["4 D > 1. Ask the user", "5 E"]


def test_appendix_letters_nest_and_titles_are_not_appendices():
    p = paper(
        ("h", "1 Intro"),
        ("h", "2 B"),
        ("h", "A Survey of Things"),
        ("h", "3 C"),
        ("h", "References"),
        ("h", "A Details"),
        ("h", "A.1 Prompts"),
        ("h", "B More"),
    )
    assert paths(p)[2] == "2 B > A Survey of Things"
    assert paths(p)[-3:] == ["A Details", "A Details > A.1 Prompts", "B More"]


def test_unnumbered_appendix_is_not_filed_under_references():
    p = paper(("h", "1 A"), ("h", "2 B"), ("h", "3 C"), ("h", "References"), ("h", "Prompt templates"))
    assert paths(p)[-1] == "Prompt templates"


def test_stray_heading_in_a_numbered_appendix_stays_there():
    p = paper(
        ("h", "1 A"),
        ("h", "2 B"),
        ("h", "References"),
        ("h", "3 Appendix"),
        ("h", "3.1 Prompts"),
        ("h", "Baselines used this prompt:"),
    )
    assert paths(p)[-1] == "3 Appendix > 3.1 Prompts > Baselines used this prompt:"


def test_paper_without_numbers_has_flat_sections():
    p = paper(("h", "Abstract"), ("h", "Methods"), ("p", "x"), ("h", "Findings"))
    assert paths(p) == ["Abstract", "Methods", "Findings"]


def test_title_is_not_a_section():
    p = paper(("h", "MemGPT: Towards LLMs as Operating Systems"), ("p", "Authors"), ("h", "Abstract"))
    assert paths(p) == ["Abstract"]


def test_table_is_one_chunk_with_caption_and_not_repeated():
    p = paper(
        ("h", "Results"),
        ("p", "Intro text."),
        ("t", "Table 2. Accuracy", [["Model", "Acc"], ["GPT-4", "32.1%"], ["+ MemGPT", "92.5%"]], 6),
        ("p", "After.", 6),
    )
    tables = [c for c in p.chunks if c.kind == "table"]
    assert len(tables) == 1 and tables[0].page == 6
    assert tables[0].text.startswith("Table 2. Accuracy\n| Model | Acc |") and "| + MemGPT | 92.5% |" in tables[0].text
    assert sum("Table 2. Accuracy" in c.text for c in p.chunks) == 1


def test_long_table_repeats_its_header():
    rows = [["Model", "Score"]] + [[f"model-{i} " + "x" * 60, str(i)] for i in range(120)]
    parts = [c.text for c in paper(("h", "R"), ("t", "Table 1", rows)).chunks]
    assert len(parts) > 1 and all(t.startswith("Table 1\n| Model | Score |") for t in parts)
    assert sum(t.count("| model-") for t in parts) == 120


def test_no_text_is_lost_and_chunks_stay_small():
    paragraphs = [f"Sentence {i} about memory. " * 40 for i in range(12)] + ["y" * 5000]
    p = paper(("h", "Body"), *[("p", t, 1 + i // 4) for i, t in enumerate(paragraphs)])
    squash = lambda s: re.sub(r"\s+", "", s)  # noqa: E731
    assert squash("".join(c.text for c in p.chunks)) == squash("".join(paragraphs))
    assert max(len(c.text) for c in p.chunks) <= 1600


def test_chunks_never_cross_a_page_and_carry_their_origin():
    p = paper(("h", "1 A"), ("p", "one", 1), ("p", "two", 2), ("h", "2 B", 2), ("p", "three", 2))
    assert [(c.text, c.page, c.section) for c in p.chunks] == [
        ("one", 1, "1 A"),
        ("two", 2, "1 A"),
        ("three", 2, "2 B"),
    ]
    assert len({c.chunk_id for c in p.chunks}) == 3 and {c.paper_id for c in p.chunks} == {"2310.08560"}


def test_references_and_affiliations_are_not_searchable():
    p = paper(("p", "UC Berkeley"), ("h", "Abstract"), ("p", "We..."), ("h", "References"), ("p", "[1] X"))
    assert [c.searchable for c in p.chunks] == [False, True, False]


def test_abstract_without_a_heading_stays_searchable():
    p = paper(("p", "We present a system."), ("h", "Introduction"), ("p", "x"))
    assert p.chunks[0].searchable
