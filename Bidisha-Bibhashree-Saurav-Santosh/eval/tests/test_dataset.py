import pytest

from eval import dataset_loader, longmemeval
from eval.dataset_source import build_questions, build_sessions


def test_dataset_is_valid():
    assert dataset_loader.validate(build_sessions(), build_questions()) == []


def test_validation_catches_unsupported_fact():
    questions = build_questions()
    questions[0]["expected_facts"] = ["99"]
    assert dataset_loader.validate(build_sessions(), questions)


def test_generate_does_not_overwrite(tmp_path):
    (tmp_path / "conversations.json").write_text('[{"teammate": 1}]', encoding="utf-8")
    with pytest.raises(FileExistsError):
        dataset_loader.generate(tmp_path)


def test_longmemeval_subset_and_conversion():
    record = {"question_type": "multi-session", "question": "Q?", "answer": 3,
              "question_date": "2023/05/01 (Mon) 10:00", "haystack_session_ids": ["a"],
              "haystack_dates": ["2023/04/10 (Mon) 23:07"],
              "haystack_sessions": [[{"role": "user", "content": "hi", "has_answer": True}]]}
    items = [{**record, "question_id": i} for i in ("b", "a", "c_abs")]
    subset = longmemeval.select_subset(items, per_type=1, abstentions=1)
    assert [x["question_id"] for x in subset] == ["c_abs", "a"]
    sessions, question = longmemeval.convert(subset[1])
    assert sessions[0]["timestamp"] == "2023-04-10T23:07:00"
    assert question["expected_answer"] == "3"
    assert "has_answer" not in sessions[0]["messages"][0]
