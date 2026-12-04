# Tripwire

A chaos-testing harness for multi-agent LLM pipelines. It runs a real agent workload through an LLM gateway, deliberately breaks the gateway and its model providers mid-request, and measures whether the system fails safely or fails silently.

## Problem

Multi-agent pipelines fan out 5-10x more LLM calls per request than a single-call app. Nobody tests what happens when one of those calls fails mid-pipeline: does the system recover cleanly, or does a single agent's failure silently corrupt the final answer with no one noticing? Tripwire answers that with measured numbers instead of assumptions.

## Architecture

```
RAG agent pipeline (planner -> retriever -> conflict check -> synthesizer -> verifier)
          |
          v
   COALAI gateway  <-------- Tripwire chaos harness (injects faults on schedule)
          |                          |
          v                          v
   Model providers              Result recorder
   (Ollama/Groq/OpenRouter)          |
          |                          v
          +----------------->  Metrics store -> Prometheus -> Grafana -> CI gate
```

**Test subject (the workload):** a 5-agent RAG pipeline over clinical guidelines.
- Planner: splits a query into sub-questions, flags whether it needs multi-source retrieval.
- Retriever agents (parallel): hybrid search (BM25 + vector) with reranking.
- Conflict & staleness check: flags when retrieved chunks disagree or cite a superseded guideline version, instead of silently blending them.
- Synthesizer: drafts a cited answer, carrying any conflict flags through.
- Verifier: re-checks the draft is grounded in its citations and that conflicts were actually surfaced; blocks the answer if not.
- Guardrails: all retrieved text is treated as untrusted (no instruction-following from documents), PII is redacted, ungrounded output is blocked.

**System under test:** [COALAI](../COALAI) — existing LLM gateway (routing, fallback, budget caps, circuit breakers). Used as-is via its `/v1/chat/completions` API; not modified by this project.

**The harness (the actual deliverable):**
- Scenario config (YAML) defines fault type, timing, and target.
- Fault dispatcher routes to one of three injectors:
  - Process killer — kills the local Ollama process mid-request.
  - Network fault proxy — injects 5xx responses / added latency on Groq/OpenRouter calls.
  - Budget drainer — zeros the COALAI ledger balance while calls are in flight.
- Result recorder captures: recovery time, whether the final answer stayed correct/grounded, cost overrun, error logs.
- Metrics feed COALAI's existing Prometheus/Grafana stack (new panels: recovery time by fault type, correctness-under-fault %, cost overrun).
- A CI gate re-runs fixed scenarios on every change and fails the build if recovery time or correctness-under-fault regresses.

## Tech stack

- Agent pipeline: Python, custom agent classes (no LangChain), `rank_bm25` + `sentence-transformers` embeddings in Chroma, cross-encoder reranker.
- Gateway: COALAI (FastAPI), unmodified, called via its OpenAI-compatible API.
- Harness: Python, YAML scenario configs, `psutil`/`subprocess` for process faults, a small mitm layer for network faults.
- Observability: Prometheus + Grafana (COALAI's existing stack).
- Eval/CI: pytest scenario runner, GitHub Actions regression gate.
- Storage: SQLite for traces and scenario results.

## Eval plan

- ~100-question clinical QA set (including a subset with intentionally conflicting/superseded source pairs) for baseline retrieval recall@k and groundedness.
- Chaos scenario suite: at minimum, one scenario per fault injector, run against the full pipeline, each producing a recovery-time and correctness-under-fault number.
- Every fixed failure gets a before/after entry in `docs/findings.md`: what broke, how it was found, the fix, the number that improved.

## Milestones

1. Baseline: single-pass hybrid-search RAG through COALAI, no agents, no chaos. Gives a starting recall@k/groundedness number.
2. Split into the 5-agent pipeline (planner/retriever/conflict-check/synthesizer/verifier).
3. Guardrails: injection defense, PII redaction, groundedness blocking.
4. Harness v1: scenario config format, fault dispatcher, one injector (process killer) working end-to-end against the live pipeline.
5. Remaining injectors (network fault proxy, budget drainer) + metrics wired into Grafana.
6. 100-question eval set, chaos scenario suite, CI regression gate.
7. Polish: demo video (a real conflict/fault caught and fixed on camera), numbers table, this README finalized.

## Target resume line

"Built Tripwire, a chaos-testing harness for multi-agent LLM pipelines — injects provider failures, timeouts, and budget exhaustion mid-request against a real 5-agent RAG system; found and fixed 3 failure modes where a single agent's failure silently corrupted the final answer; reduced mean time to recovery from Xs to Ys and achieved 0% silent-failure rate across N chaos scenarios post-fix."
