import pytest

from furniture_search.synonyms import expand, load_synonyms, parse

PAIRS = {"small couch": "loveseat", "couch": "sofa", "bedside table": "nightstand"}


@pytest.mark.parametrize("query, expected", [
    ("small couch for a reading corner", "small couch or loveseat for a reading corner"),  # longest phrase wins
    ("Small  Couches", "Small  Couches or loveseat"),  # case, spacing and plurals
    ("grey couch", "grey couch or sofa"),
    ("couch and couch", "couch or sofa and couch"),  # added once
    ("couch or sofas", "couch or sofas"),  # already there
    ("couch covers", "couch covers"),  # a different product
    ("bedside table lamp", "bedside table lamp"),
    ("couchette", "couchette"),  # whole words only
    ("oak desk", "oak desk"),
])
def test_expand(query, expected):
    assert expand(query, PAIRS)[0] == expected


def test_reports_added_words_and_handles_an_empty_list():
    assert expand("couch with bedside table", PAIRS)[1] == ["sofa", "nightstand"]
    assert expand("couch", {}) == ("couch", [])


def test_parse_skips_comments_and_rejects_bad_lines():
    assert parse("# note\n\nBig  Chair = Armchair # why\n") == {"big chair": "armchair"}
    with pytest.raises(ValueError, match="line 2"):
        parse("a = b\nno equals sign")


def test_shipped_list_loads():
    assert load_synonyms()["small couch"] == "loveseat"
