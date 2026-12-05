"""Stage 2: the full 5-agent pipeline (planner -> retriever -> conflict-check ->
synthesizer -> verifier), with one bounded retry if verification fails.
"""
from __future__ import annotations

import time
from dataclasses import dataclass

import httpx

from tripwire.agents import planner, retriever as retriever_agent
from tripwire.agents.conflict_check import ConflictResult, check_conflicts
from tripwire.agents.semantic_verifier import semantic_verify
from tripwire.agents.synthesizer import synthesize
from tripwire.agents.verifier import verify
from tripwire.gateway_client import GatewayClient
from tripwire.retrieval import BM25Retriever, RetrievedChunk

MAX_RETRIES = 1


@dataclass(frozen=True)
class PipelineResult:
    answer: str | None
    verified: bool
    verify_reasons: list[str]
    retrieved: list[RetrievedChunk]
    conflicts: ConflictResult
    retries: int
    retry_history: list[list[str]]  # verify_reasons from each failed attempt, in order
    latency_s: float
    cost_usd: float | None
    failed: bool = False
    error_type: str | None = None
    error_message: str | None = None
    semantic_checked: bool = False  # True once a semantic check actually ran (heuristic must pass first)


def run(
    query: str,
    retriever: BM25Retriever,
    client: GatewayClient,
    model: str,
    k: int = 3,
    semantic_check: bool = True,
    judge_model: str | None = None,
) -> PipelineResult:
    plan_result = planner.plan(query)
    chunks = retriever_agent.retrieve_for_subqueries(plan_result.subqueries, retriever, k=k)
    conflicts = check_conflicts(chunks)

    total_latency = 0.0
    total_cost = 0.0
    cost_seen = False
    retry_feedback: str | None = None
    chat_result = None
    retry_history: list[list[str]] = []
    final_verified = False
    final_reasons: list[str] = ["not yet run"]
    semantic_checked = False
    judge = judge_model or model

    call_start = time.perf_counter()
    for attempt in range(MAX_RETRIES + 1):
        try:
            chat_result = synthesize(query, chunks, conflicts, client, model, retry_feedback=retry_feedback)
        except (httpx.TransportError, httpx.HTTPStatusError) as exc:
            return PipelineResult(
                answer=None,
                verified=False,
                verify_reasons=["gateway call failed"],
                retrieved=chunks,
                conflicts=conflicts,
                retries=attempt,
                retry_history=retry_history,
                latency_s=time.perf_counter() - call_start,
                cost_usd=total_cost if cost_seen else None,
                failed=True,
                error_type=type(exc).__name__,
                error_message=str(exc),
            )
        total_latency += chat_result.latency_s
        if chat_result.cost_usd is not None:
            total_cost += chat_result.cost_usd
            cost_seen = True

        heuristic = verify(chat_result.text, chunks, conflicts)
        if not heuristic.verified:
            final_verified, final_reasons = False, heuristic.reasons
        elif semantic_check:
            # Only spend the extra LLM call once the free, deterministic checks already pass.
            try:
                semantic = semantic_verify(chat_result.text, chunks, client, judge)
            except (httpx.TransportError, httpx.HTTPStatusError) as exc:
                return PipelineResult(
                    answer=chat_result.text,
                    verified=False,
                    verify_reasons=["gateway call failed during semantic verification"],
                    retrieved=chunks,
                    conflicts=conflicts,
                    retries=attempt,
                    retry_history=retry_history,
                    latency_s=time.perf_counter() - call_start,
                    cost_usd=total_cost if cost_seen else None,
                    failed=True,
                    error_type=type(exc).__name__,
                    error_message=str(exc),
                    semantic_checked=True,
                )
            semantic_checked = True
            total_latency += semantic.latency_s
            if semantic.cost_usd is not None:
                total_cost += semantic.cost_usd
                cost_seen = True
            final_verified, final_reasons = semantic.grounded, semantic.issues
        else:
            final_verified, final_reasons = True, []

        if final_verified:
            break
        retry_history.append(final_reasons)
        retry_feedback = "; ".join(final_reasons)

    return PipelineResult(
        answer=chat_result.text,
        verified=final_verified,
        verify_reasons=final_reasons,
        retrieved=chunks,
        conflicts=conflicts,
        retries=attempt,
        retry_history=retry_history,
        latency_s=total_latency,
        cost_usd=total_cost if cost_seen else None,
        semantic_checked=semantic_checked,
    )
