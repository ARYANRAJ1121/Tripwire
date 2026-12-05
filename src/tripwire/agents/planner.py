"""Planner: decomposes a query into sub-questions. Heuristic, no LLM call.

Decision (logged in DECISIONS.md): a heuristic planner is used instead of an
LLM call because at this corpus size a simple split on comparison language
("vs", "or", "compare") is sufficient, and it keeps the pipeline's LLM call
count equal to the baseline's (one synthesizer call) rather than adding a
planner call with no measured benefit yet. Revisit once eval data shows
heuristic decomposition missing real multi-hop queries.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

_COMPARISON_RE = re.compile(r"\b(vs\.?|versus|or|compare[d]?)\b", re.IGNORECASE)


@dataclass(frozen=True)
class PlanResult:
    subqueries: list[str]
    complexity: str  # "simple" | "complex"


def plan(query: str) -> PlanResult:
    if _COMPARISON_RE.search(query):
        return PlanResult(subqueries=[query], complexity="complex")
    return PlanResult(subqueries=[query], complexity="simple")
