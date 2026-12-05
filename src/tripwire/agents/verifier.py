"""Verifier agent: heuristic checks, no LLM call.

Deliberately deterministic and free: these three checks don't need a model
to answer, so spending an extra LLM call on them would cost latency/money
for no measured benefit. What this verifier does NOT catch: deep semantic
groundedness (F1 from Stage 1 findings) -- whether the answer's claims
actually match what the source says, beyond citing the right doc_id. That
needs a model-based check and is a logged open item, not built here.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from tripwire.agents.conflict_check import ConflictResult
from tripwire.retrieval import RetrievedChunk

_CITATION_RE = re.compile(r"\[([a-z0-9_-]+)\]", re.IGNORECASE)
_CONFLICT_LANGUAGE_RE = re.compile(
    r"\b(differ|instead|updated?|supersed|previously|now recommend|revis|change[d]?|current)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class VerifyResult:
    verified: bool
    reasons: list[str]


def verify(answer: str, chunks: list[RetrievedChunk], conflicts: ConflictResult) -> VerifyResult:
    reasons = []
    known_ids = {c.doc.doc_id for c in chunks}
    cited_ids = set(_CITATION_RE.findall(answer))

    fabricated = cited_ids - known_ids
    if fabricated:
        reasons.append(f"cites unknown doc_id(s): {sorted(fabricated)}")

    non_citation_text = _CITATION_RE.sub("", answer).strip()
    if len(non_citation_text.split()) < 4:
        reasons.append("answer is empty or just a citation marker, not a real sentence")

    for conflict in conflicts.conflicts:
        pair = {conflict.old_doc_id, conflict.new_doc_id}
        if not pair.issubset(cited_ids):
            reasons.append(f"conflict {conflict.old_doc_id}/{conflict.new_doc_id} not both cited")
        elif not _CONFLICT_LANGUAGE_RE.search(answer):
            reasons.append("conflict exists but answer doesn't explicitly say guidance changed")

    return VerifyResult(verified=len(reasons) == 0, reasons=reasons)
