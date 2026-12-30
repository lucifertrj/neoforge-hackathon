from unittest.mock import patch
import json

from papertrail.services import papers
from papertrail.services.agent import _parse_winner_scorecard


def test_search_index_returns_auditable_rrf_scores() -> None:
    dense = [
        {
            "chunk_id": "shared",
            "paper_id": "paper-a",
            "paper_title": "Paper A",
            "text": "exact exact semantic evidence",
            "dense_score": 0.8,
        },
        {
            "chunk_id": "dense-only",
            "paper_id": "paper-b",
            "paper_title": "Paper B",
            "text": "semantic evidence",
            "dense_score": 0.7,
        },
    ]
    lexical = [
        {
            "chunk_id": "shared",
            "paper_id": "paper-a",
            "paper_title": "Paper A",
            "text": "exact exact semantic evidence",
        },
        {
            "chunk_id": "lexical-only",
            "paper_id": "paper-c",
            "paper_title": "Paper C",
            "text": "exact evidence",
        },
    ]

    with (
        patch.object(papers, "dense_search", return_value=dense),
        patch.object(papers, "lexical_search", return_value=lexical),
    ):
        results = papers.search_index("exact", limit=3)

    assert results[0]["chunk_id"] == "shared"
    assert results[0]["rrf_score"] == round(2 / 61, 6)
    assert results[0]["score"] == round(results[0]["rrf_score"] * 30, 4)
    assert all("_rrf" not in result for result in results)
    assert all("rrf_score" in result for result in results)


def test_winner_scorecard_uses_weighted_scores_with_matching_citations() -> None:
    requirements = [
        {"paper_id": "paper-a", "title": "Paper A"},
        {"paper_id": "paper-b", "title": "Paper B"},
    ]
    sources = [
        {"paper_id": "paper-a"},
        {"paper_id": "paper-b"},
    ]
    dimensions = [
        "question_fit",
        "method_rigor",
        "evidence_strength",
        "transparency_and_limitations",
    ]
    payload = {"papers": []}
    for paper_id, scores in (("paper-a", [9, 8.5, 9, 8]), ("paper-b", [8, 7, 7, 7])):
        payload["papers"].append({
            "paper_id": paper_id,
            "scores": {
                dimension: {"score": score, "citations": [1 if paper_id == "paper-a" else 2]}
                for dimension, score in zip(dimensions, scores, strict=True)
            },
        })

    answer, card = _parse_winner_scorecard(
        "Comparison answer.\nPAPER_SCORECARD_JSON:" + json.dumps(payload),
        requirements,
        sources,
    )

    assert answer == "Comparison answer."
    assert card is not None
    assert card["winner_title"] == "Paper A"
    assert card["papers"][0]["weighted_score"] == 8.68
    assert card["papers"][0]["weight_covered"] == 100


def test_winner_scorecard_withholds_winner_without_enough_valid_evidence() -> None:
    requirements = [
        {"paper_id": "paper-a", "title": "Paper A"},
        {"paper_id": "paper-b", "title": "Paper B"},
    ]
    sources = [{"paper_id": "paper-a"}, {"paper_id": "paper-b"}]
    scores = {
        key: {"score": 9, "citations": [2]}
        for key in ("question_fit", "method_rigor", "evidence_strength", "transparency_and_limitations")
    }
    payload = {"papers": [
        {"paper_id": "paper-a", "scores": scores},
        {"paper_id": "paper-b", "scores": {
            key: {"score": 8, "citations": [2]} for key in scores
        }},
    ]}

    _answer, card = _parse_winner_scorecard(
        "Answer.\nPAPER_SCORECARD_JSON:" + json.dumps(payload), requirements, sources
    )

    assert card is not None
    assert card["status"] == "insufficient_evidence"
    assert card["winner_paper_id"] is None
    assert card["papers"][0]["weight_covered"] == 0
