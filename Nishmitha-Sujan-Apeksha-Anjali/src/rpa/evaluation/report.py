"""Turns answers, hand scores, and traces into the write-up."""

import math
from collections.abc import Callable
from pathlib import Path
from statistics import median

from pydantic import BaseModel

from ..models import Usage
from ..trace import TraceRecord
from ..trace import load as load_trace
from .questions import TYPES, Question, Type
from .run import Arm, Route, Row, Run
from .scoring import Mark, Scores

NAMES: dict[Arm, str] = {"rag": "Plain RAG", "agent": "Agent", "closed_book": "No papers"}


class Outcome(BaseModel):
    """One answer with its score. A question that failed with an error scores 0."""

    question: Question
    arm: Arm
    score: int
    status: str
    seconds: float
    usage: Usage
    tool_calls: int


class ToolUse(BaseModel):
    """What the agent did for one question, read from its trace."""

    calls: list[str]
    searched_arxiv: bool = False
    reached: set[str] = set()  # papers it got passages from
    weak: int = 0
    failed: int = 0

    def problem(self, q: Question) -> str:
        """A rule of thumb that points a reader to the traces worth reading. It is not a score."""
        if missing := q.papers - self.reached:
            return f"never saw {', '.join(sorted(missing))}"
        if q.type != "new_paper" and self.searched_arxiv:
            return "searched arXiv although the papers are in the index"
        if q.type == "single_fact" and len(self.calls) > 2:
            return f"used {len(self.calls)} calls for one fact"
        return ""


class Policy(BaseModel):
    name: str
    score: int
    cost: float
    seconds: float
    tokens: int
    to_agent: int


def outcomes(questions: list[Question], rows: list[Row], scores: Scores) -> list[Outcome]:
    by_id = {q.id: q for q in questions}
    out = []
    for r in rows:
        mark, q, result = scores.answers.get(r.key), by_id[r.question_id], r.result
        if result is None:
            failed = Outcome(question=q, arm=r.arm, score=0, status="error", seconds=0, usage=Usage(), tool_calls=0)
            out.append(failed)
        elif mark:
            scored = {"question": q, "arm": r.arm, "score": mark.score, "status": result.answer.status}
            out.append(Outcome(**scored, seconds=result.seconds, usage=result.usage, tool_calls=result.tool_calls))
    return out


def interval(right: int, n: int) -> tuple[float, float]:
    """95% Wilson interval for a share. Ten questions leave it wide, and the report should show that."""
    if not n:
        return 0, 1
    z, p = 1.96, right / n
    mid = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return max(0.0, mid - half), min(1.0, mid + half)


def head_to_head(done: list[Outcome], type_: Type) -> tuple[int, int, int]:
    """Questions the agent answered better, worse, and equally well."""
    rag = {o.question.id: o.score for o in done if o.arm == "rag" and o.question.type == type_}
    agent = {o.question.id: o.score for o in done if o.arm == "agent" and o.question.type == type_}
    both = rag.keys() & agent.keys()
    better = sum(agent[i] > rag[i] for i in both)
    worse = sum(agent[i] < rag[i] for i in both)
    return better, worse, len(both) - better - worse


def policies(done: list[Outcome], routes: dict[str, Route]) -> list[Policy]:
    """What each way of choosing between the two would have scored and cost, worked out from the stored answers."""
    rag = {o.question.id: o for o in done if o.arm == "rag"}
    agent = {o.question.id: o for o in done if o.arm == "agent"}
    ids = sorted(rag.keys() & agent.keys() & routes.keys())
    choices: dict[str, Callable[[str], list[Outcome]]] = {
        "Always plain RAG": lambda i: [rag[i]],
        "Always the agent": lambda i: [agent[i]],
        "Classify, then escalate": lambda i: [agent[i]] if routes[i].route != "simple" else _escalate(rag[i], agent[i]),
        "Plain RAG, then escalate": lambda i: _escalate(rag[i], agent[i]),
    }
    out = []
    for name, choose in choices.items():
        used = {i: choose(i) for i in ids}
        asks = [routes[i] for i in ids] if name.startswith("Classify") else []
        out.append(
            Policy(
                name=name,
                score=sum(u[-1].score for u in used.values()),
                cost=sum(o.usage.cost_usd for u in used.values() for o in u) + sum(r.usage.cost_usd for r in asks),
                seconds=sum(o.seconds for u in used.values() for o in u) + sum(r.seconds for r in asks),
                tokens=sum(o.usage.total_tokens for u in used.values() for o in u)
                + sum(r.usage.total_tokens for r in asks),
                to_agent=sum(u[-1].arm == "agent" for u in used.values()),
            )
        )
    return out


def _escalate(quick: Outcome, slow: Outcome) -> list[Outcome]:
    return [quick] if quick.status == "answered" else [quick, slow]


def best_policy(found: list[Policy]) -> Policy | None:
    """The cheapest within two points (one question) of always using the agent."""
    target = next((p.score for p in found if p.name == "Always the agent"), 0) - 2
    return min((p for p in found if p.score >= target), key=lambda p: p.cost, default=None)


def tool_use(record: TraceRecord) -> ToolUse:
    use = ToolUse(calls=[], reached={p.chunk.paper_id for p in record.evidence})
    for s in record.steps:
        if s.kind == "tool":
            use.calls.append(s.name)
            use.searched_arxiv |= s.name == "search_arxiv"
            use.failed += bool(s.error)
        elif s.kind == "grade":
            use.weak += s.output.get("verdict") == "weak"
    return use


def write(run: Run, questions: list[Question], scores: Scores) -> str:
    rows, routes = run.rows(), run.routes()
    done = outcomes(questions, rows, scores)
    want = [f"{q.id}/{arm}" for q in questions for arm in ("rag", "agent")]
    have = {f"{o.question.id}/{o.arm}" for o in done}
    missing = [k for k in want if k not in have]
    config = run.config
    settings = config.get("settings", {})
    assert isinstance(settings, dict)
    lines = [
        "# Is the agent worth its extra calls?",
        "",
        f"Model {settings.get('model', 'unknown')}, effort {settings.get('answer_effort', 'unknown')}, "
        f"{settings.get('retrieval_mode', '')} retrieval of {settings.get('top_k', '')} passages, code at "
        f"{config.get('commit', 'unknown')}, question set {config.get('questions', 'unknown')}. "
        "Reviewers assign 0 to 2 points per answer without seeing which system wrote it.",
        "",
    ]
    if missing:
        lines += [
            f"**Not finished: {len(missing)} of {len(want)} answers have no score yet, so nothing below about "
            "quality is a result.** Tokens, seconds and cost need no scores.",
            "",
        ]
    unscored = Scores(answers={r.key: Mark(score=0) for r in rows if r.result})
    lines += (
        _verdicts(done)
        + _quality(done)
        + _spending(outcomes(questions, rows, unscored))
        + _routing(policies(done, routes))
    )
    lines += _tools(run, questions, rows, scores) + _each(questions, done, scores)
    return "\n".join(lines) + "\n"


def _verdicts(done: list[Outcome]) -> list[str]:
    lines = ["## Which question types justify the extra calls", ""]
    lines += ["| Question type | Agent better | Agent worse | Same | Cost of the agent | Worth it |"]
    lines += ["| --- | --- | --- | --- | --- | --- |"]
    for t, name in TYPES.items():
        better, worse, same = head_to_head(done, t)
        if not better + worse + same:
            continue
        times = _ratio(
            [o.usage.cost_usd for o in _pick(done, "agent", t)], [o.usage.cost_usd for o in _pick(done, "rag", t)]
        )
        verdict = "yes" if better > worse else "no"
        if 0 < better - worse <= 1:
            verdict = "yes, by one question only"
        lines.append(f"| {name} | {better} | {worse} | {same} | {times} | {verdict} |")
    return [
        *lines,
        "",
        "Rule, fixed before the run: the agent is worth it for a type when it wins more questions than it loses.",
        "",
    ]


def _quality(done: list[Outcome]) -> list[str]:
    lines = [
        "## Quality",
        "",
        "| Question type | System | Points | Fully right | 95% interval | No answer | Confidently wrong |",
    ]
    lines += ["| --- | --- | --- | --- | --- | --- | --- |"]
    for t, name in TYPES.items():
        for arm, label in NAMES.items():
            if not (got := _pick(done, arm, t)):
                continue
            right = sum(o.score == 2 for o in got)
            low, high = interval(right, len(got))
            silent = sum(o.status in ("not_found", "error") for o in got)
            wrong = sum(o.score == 0 and o.status in ("answered", "partial") for o in got)
            lines.append(
                f"| {name} | {label} | {sum(o.score for o in got)}/{2 * len(got)} | {right}/{len(got)} | "
                f"{low:.0%} to {high:.0%} | {silent} | {wrong} |"
            )
    return [*lines, ""]


def _spending(done: list[Outcome]) -> list[str]:
    lines = ["## Tokens, seconds, and cost for one question", "", "Median, with the highest in brackets.", ""]
    lines += [
        "| Question type | System | Tokens | Seconds | Cost | Tool calls |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for t, name in TYPES.items():
        for arm, label in NAMES.items():
            if not (got := [o for o in _pick(done, arm, t) if o.status != "error"]):
                continue
            tokens, seconds = [o.usage.total_tokens for o in got], [o.seconds for o in got]
            cost, calls = [o.usage.cost_usd for o in got], [o.tool_calls for o in got]
            lines.append(
                f"| {name} | {label} | {median(tokens):,.0f} ({max(tokens):,}) | {median(seconds):.1f} "
                f"({max(seconds):.1f}) | ${median(cost):.4f} (${max(cost):.4f}) | {median(calls):g} ({max(calls)}) |"
            )
    return [*lines, ""]


def _routing(found: list[Policy]) -> list[str]:
    if not found or not any(p.tokens for p in found):
        return []
    agent = next(p for p in found if p.name == "Always the agent")
    lines = [
        "## Routing easy questions to plain RAG",
        "",
        "| Policy | Points | Sent to the agent | Tokens | Seconds | Cost | Saved |",
    ]
    lines += ["| --- | --- | --- | --- | --- | --- | --- |"]
    for p in found:
        saved = 1 - p.cost / agent.cost if agent.cost else 0
        lines.append(
            f"| {p.name} | {p.score} | {p.to_agent} | {p.tokens:,} | {p.seconds:.0f} | ${p.cost:.2f} | {saved:.0%} |"
        )
    best = best_policy(found)
    return [
        *lines,
        "",
        f"The cheapest policy within one question of always using the agent: **{best.name if best else 'none'}**.",
        "These totals are worked out from the answers above, not from a separate run. An escalated question is charged "
        "for both answers, which is slightly too much: in use, the agent starts from what plain RAG found.",
        "",
    ]


def _tools(run: Run, questions: list[Question], rows: list[Row], scores: Scores) -> list[str]:
    lines = [
        "## Tool choice",
        "",
        "| Question | Tools used, in order | Weak results | Look at the trace | Judged by hand |",
    ]
    lines += ["| --- | --- | --- | --- | --- |"]
    results = {r.question_id: r.result for r in rows if r.arm == "agent" and r.result}
    for q in questions:
        result = results.get(q.id)
        record = load_trace(result.run_id, run.folder / "traces") if result else None
        if record is None:
            continue
        use, mark = tool_use(record), scores.tools.get(q.id)
        judged = "" if mark is None else ("sensible" if mark.sensible else "not sensible")
        if mark and mark.note:
            judged += f": {mark.note}"
        calls, weak = ", ".join(use.calls) or "none", "yes" if use.weak else ""
        lines.append(f"| {q.id} | {calls} | {weak} | {use.problem(q)} | {_cell(judged)} |")
    return [*lines, ""]


def _each(questions: list[Question], done: list[Outcome], scores: Scores) -> list[str]:
    got = {(o.question.id, o.arm): o for o in done}
    arms = [a for a in NAMES if any(arm == a for _, arm in got)]
    lines = ["## Every question", "", "| | Question | " + " | ".join(NAMES[a] for a in arms) + " | Notes |"]
    lines += ["| --- | --- | " + " | ".join("---" for _ in arms) + " | --- |"]
    for q in questions:
        cells = [f"{o.score} ({o.status})" if (o := got.get((q.id, a))) else "" for a in arms]
        notes = "; ".join(m.note for a in arms if (m := scores.answers.get(f"{q.id}/{a}")) and m.note)
        lines.append(f"| {q.id} | {_cell(q.question)} | {' | '.join(cells)} | {_cell(notes)} |")
    return lines


def _pick(done: list[Outcome], arm: Arm, type_: Type) -> list[Outcome]:
    return [o for o in done if o.arm == arm and o.question.type == type_]


def _ratio(a: list[float], b: list[float]) -> str:
    return f"{sum(a) / sum(b):.1f} times plain RAG" if a and sum(b) else "unknown"


def _cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ")


def save(run: Run, text: str, out: Path | None) -> Path:
    path = out or run.folder / "report.md"
    path.write_text(text, encoding="utf-8")
    return path
