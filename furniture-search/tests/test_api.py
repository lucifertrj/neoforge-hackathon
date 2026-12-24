import pytest
from fastapi.testclient import TestClient

from furniture_search.api import app, tidy


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def test_tidy():
    assert tidy("all-clad 7 qt . slow cooker") == "All-clad 7 qt. slow cooker"
    assert tidy("oak . solid", sentences=True) == "Oak. Solid"
    assert tidy("looks great.made of oak") == "Looks great. made of oak"
    assert tidy("vezina 65 '' loveseat") == "Vezina 65″ loveseat"


def test_search_with_labels(client):
    r = client.get("/api/search", params={"q": "Small curtain rods"}).json()
    assert len(r["results"]) == 10 and r["labelled_query"]
    assert any(x["label"] == "exact" for x in r["results"])


def test_filters_and_empty(client):
    r = client.get("/api/search", params={"q": "chair", "product_class": "Sofas", "min_rating": 4.5}).json()
    assert r["results"] and all("Sofas" in x["classes"] and x["rating"] >= 4.5 for x in r["results"])
    assert client.get("/api/search", params={"q": "chair", "product_class": "Nope"}).json()["results"] == []
    assert client.get("/api/search", params={"q": " "}).json()["results"] == []


def test_bad_input_is_rejected(client):
    assert client.get("/api/search", params={"q": "a", "mode": "x"}).status_code == 422
    assert client.get("/api/search", params={"q": "a", "k": 9999}).status_code == 422
    assert client.get("/api/search").status_code == 422


def test_page_and_classes(client):
    assert "Furniture search" in client.get("/").text
    assert "Sofas" in [c["name"] for c in client.get("/api/classes").json()]


def test_reports_added_synonyms_only_where_used(client):
    get = lambda mode: client.get("/api/search", params={"q": "small couch", "mode": mode}).json()["added"]
    assert get("hybrid") == ["loveseat"] and get("bm25") == []


def test_compare_returns_both_rankings(client):
    r = client.get("/api/search", params={"q": "oak desk", "compare": True}).json()
    alone = client.get("/api/search", params={"q": "oak desk", "mode": "bm25"}).json()
    assert [x["id"] for x in r["keyword"]["results"]] == [x["id"] for x in alone["results"]]
    assert alone["keyword"] is None


def test_product_page(client):
    first = client.get("/api/search", params={"q": "leather sofa"}).json()["results"][0]
    p = client.get(f"/api/products/{first['id']}").json()
    assert p["name"] == first["name"] and p["widths"] == first["widths"] and len(p["similar"]) == 6
    assert client.get("/api/products/999999999").status_code == 404
