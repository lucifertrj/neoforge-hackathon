import pytest
from qdrant_client import QdrantClient

from rpa.embed import HashEmbedder, tokens
from rpa.index import IndexNotReady, PaperIndex, connect
from rpa.library import find_section, outline, section_chunks

from .helpers import paper

MEMGPT = paper(
    ("h", "Abstract"),
    ("p", "Virtual context management."),
    ("h", "1 Intro"),
    ("h", "2 Experiments"),
    ("p", "MemGPT with GPT-4 reaches 92.5% accuracy on deep memory retrieval."),
    ("h", "2.1 Setup"),
    ("p", "Setup text."),
    ("h", "3 Conclusion"),
    ("p", "Done."),
    ("h", "References"),
    ("p", "Zanzibar et al. 2020"),
)
ZEP = paper(("h", "Abstract"), ("p", "A temporal knowledge graph."), paper_id="2501.13956", title="Zep", short="Zep")


@pytest.fixture
def index():
    i = PaperIndex(QdrantClient(":memory:"), HashEmbedder())
    i.add(MEMGPT)
    i.add(ZEP)
    return i


@pytest.mark.parametrize("mode", ["dense", "bm25", "hybrid"])
def test_every_mode_finds_the_passage_with_its_origin(index, mode):
    top = index.search("GPT-4 accuracy deep memory retrieval", 3, mode)[0]
    assert (top.paper_id, top.section, top.page) == ("2310.08560", "2 Experiments", 1)


def test_adding_again_leaves_no_duplicates(index):
    before = index.count()
    index.add(MEMGPT)
    assert index.count() == before


def test_references_cannot_be_found(index):
    assert all("Zanzibar" not in c.text for c in index.search("Zanzibar 2020", 20, "bm25"))


def test_empty_and_mismatched_indexes_say_what_to_do(index):
    with pytest.raises(IndexNotReady, match="nothing has been indexed"):
        PaperIndex(QdrantClient(":memory:"), HashEmbedder()).search("x")

    class Other(HashEmbedder):
        name = "another"

    with pytest.raises(IndexNotReady, match="different embedding model"):
        PaperIndex(index.client, Other()).search("x")


def test_second_process_on_the_embedded_index_gets_a_clear_message(tmp_path):
    first = connect("", "", str(tmp_path / "q"))
    with pytest.raises(IndexNotReady, match="RPA_QDRANT_URL"):
        connect("", "", str(tmp_path / "q"))
    first.close()


def test_tokens_match_names_and_plurals():
    assert "gpt-4" in tokens("GPT-4") and "4" in tokens("GPT-4")
    assert tokens("memories") == tokens("memory")


@pytest.mark.parametrize(
    "wanted, found",
    [
        ("2.1", "Setup"),
        ("Section 2.1", "Setup"),
        ("setup", "Setup"),
        ("2 Experiments > 2.1 Setup", "Setup"),
        ("experiments", "Experiments"),
        ("evaluation", "Experiments"),
        ("Results", "Experiments"),
        ("conclusions", "Conclusion"),
        ("expermients", "Experiments"),
        ("abstract", "Abstract"),
    ],
)
def test_sections_are_found_by_the_names_people_use(wanted, found):
    assert find_section(MEMGPT, wanted).name == found


@pytest.mark.parametrize("wanted", ["quantum chromodynamics", "", "9.9"])
def test_unknown_section_is_not_guessed(wanted):
    assert find_section(MEMGPT, wanted) is None


def test_section_includes_its_subsections():
    texts = [c.text for c in section_chunks(MEMGPT, find_section(MEMGPT, "2"))]
    assert texts[-1] == "Setup text." and len(texts) == 2
    assert "2.1 Setup" in outline(MEMGPT)


def test_failed_replacement_keeps_existing_paper(index, monkeypatch):
    before = index.count(MEMGPT.meta.paper_id)

    def fail(*args, **kwargs):
        raise RuntimeError("write failed")

    monkeypatch.setattr(index.client, "upsert", fail)
    with pytest.raises(RuntimeError, match="write failed"):
        index.add(MEMGPT)
    assert index.count(MEMGPT.meta.paper_id) == before > 0


def test_shorter_replacement_removes_only_stale_chunks(index):
    other = index.count(ZEP.meta.paper_id)
    remaining = [c for c in MEMGPT.chunks if c.searchable][:1]
    index.add(MEMGPT.model_copy(update={"chunks": remaining}))
    assert index.count(MEMGPT.meta.paper_id) == 1
    assert index.count(ZEP.meta.paper_id) == other > 0
