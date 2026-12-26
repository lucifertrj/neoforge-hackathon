"""The five systems, from simplest to most capable, and one ablation (c0)."""
from . import agent, baseline, corrective, graph_lane, guarded

SYSTEMS = {
    "baseline": baseline.answer,
    "a": corrective.answer,
    "b": agent.answer,
    "c": guarded.answer,
    "d": graph_lane.answer,
    "c0": guarded.answer_unchecked,
}
LABELS = {
    "baseline": "Baseline: plain RAG",
    "a": "A: corrective workflow",
    "b": "B: tool-calling agent",
    "c": "C: router + guardrails",
    "d": "D: C + citation graph",
    "c0": "C without its checks",
}
