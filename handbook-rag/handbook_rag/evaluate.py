"""Measure retrieval hit rate, faithfulness and refusal accuracy."""
import argparse
import json

from . import llm, rag, store

JUDGE = "Reply YES if every claim in the answer is supported by the sources, otherwise NO."


def is_hit(expected, chunks, section=""):
    return any(
        expected in c["url"] and section.lower() in c["heading_path"].lower() for c in chunks
    )


def ratio(values):
    return f"{sum(values)}/{len(values)}" if values else "n/a"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("questions", nargs="?", default="eval/questions.json")
    parser.add_argument("--retrieval-only", action="store_true", help="no LLM calls")
    args = parser.parse_args()
    with open(args.questions, encoding="utf-8") as f:
        questions = json.load(f)

    hits, faithful, refusals, rows = [], [], [], []
    for item in questions:
        expected = item["expected"]  # None means unanswerable
        row = {"question": item["question"]}
        if args.retrieval_only:
            chunks = store.search(item["question"])
        else:
            reply, chunks = rag.answer(item["question"])
            row["answer"] = reply
            refused = reply.strip() == rag.REFUSAL
            if expected is None:
                refusals.append(refused)
            elif not refused:
                verdict = llm.complete(JUDGE, f"Sources:\n{rag.format_sources(chunks)}\n\nAnswer:\n{reply}", 100)
                faithful.append(verdict.upper().startswith("YES"))
        if expected is not None:
            row["hit"] = is_hit(expected, chunks, item.get("section", ""))
            hits.append(row["hit"])
        row["retrieved"] = [c["url"] for c in chunks]
        rows.append(row)

    with open("eval/results.json", "w", encoding="utf-8") as f:
        json.dump(rows, f, indent=2)
    print(f"Retrieval hit rate: {ratio(hits)}")
    if not args.retrieval_only:
        print(f"Faithfulness:       {ratio(faithful)}")
        print(f"Refusal accuracy:   {ratio(refusals)}")


if __name__ == "__main__":
    main()
