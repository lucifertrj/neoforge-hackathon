import numpy as np
import pytest

from furniture_search.bm25 import BM25Search
from furniture_search.engine import SearchEngine, rrf
from furniture_search.features import kind_of, narrowest_widths, parse


def test_rrf_rewards_agreement():
    fused = [d for d, _ in rrf([[1, 2, 3], [4, 2, 5]], [0.5, 0.5])]
    assert fused[0] == 2 and set(fused) == {1, 2, 3, 4, 5}


def test_bm25_stems_masks_and_never_pads():
    s = BM25Search(["red sofas", "blue sofa", "oak table"])
    assert {i for i, _ in s.search("sofa", 3)} == {0, 1}
    assert [i for i, _ in s.search("sofa", 3, np.array([False, True, True]))] == [1]
    assert s.search("zzz", 3) == [] and s.search("!!", 3) == []


@pytest.fixture(scope="module")
def engine():
    e = SearchEngine()
    yield e
    e.dense.close()


def test_dense_ids_line_up_with_products(engine):
    row = 1  # "all-clad 7 qt . slow cooker"
    assert row in [i for i, _ in engine.search(engine.products.product_name[row], "dense", 5)]


@pytest.mark.parametrize("mode", ["bm25", "dense", "hybrid", "rerank"])
def test_filters_hold_in_every_mode(engine, mode):
    hits = engine.search("comfortable couch", mode, 10, product_class="Sofas", min_rating=4.5)
    assert len(hits) == 10
    for i, _ in hits:
        assert "Sofas" in engine.classes[i] and engine.ratings[i] >= 4.5


def test_empty_query_and_bad_mode(engine):
    assert engine.search("   ") == []
    with pytest.raises(ValueError):
        engine.search("sofa", "magic")


def test_loveseat_query_finds_loveseats(engine):
    names = [engine.products.product_name[i] for i, _ in engine.search("loveseat", "dense", 10)]
    assert sum("loveseat" in n for n in names) >= 8


@pytest.mark.parametrize("mode", ["hybrid", "rerank"])
def test_small_couch_finds_loveseats(engine, mode):
    names = [engine.products.product_name[i] for i, _ in engine.search("small couch for a reading corner", mode, 10)]
    assert any("loveseat" in n for n in names)


@pytest.mark.parametrize("mode", ["bm25", "dense"])
def test_synonyms_leave_the_baselines_alone(engine, mode):
    assert engine.search("small couch", mode, 10) == engine.search("small couch", mode, 10, synonyms=False)


def test_width_filter_and_similar(engine):
    hits = engine.search("desk", "hybrid", 10, max_width=40)
    assert len(hits) == 10 and all(narrowest_widths()[i] <= 40 for i, _ in hits)
    sofa = engine.search("leather sofa", "bm25", 1)[0][0]
    similar = [i for i, _ in engine.similar(sofa)]
    assert len(similar) == 6 and sofa not in similar


def test_details_read_sizes_and_shapes():
    assert parse("color : red|color : blue|overallheight-toptobottom:31") == {
        "color": ["red", "blue"], "overallheight-toptobottom": ["31"]}
    assert [kind_of([c]) for c in ("Sofas", "Beds", "Area Rugs", "Bedding Sets", "Nightstands")] == [
        "sofa", "bed", "rug", "box", "nightstand"]
    assert kind_of([], "cairo console table") == "table"
