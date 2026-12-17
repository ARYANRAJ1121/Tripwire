<div align="center">

# Tripwire

**A chaos-testing harness for multi-agent LLM pipelines.**

[![CI](https://github.com/ARYANRAJ1121/Tripwire/actions/workflows/ci.yml/badge.svg)](https://github.com/ARYANRAJ1121/Tripwire/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.11-blue)
![Tests](https://img.shields.io/badge/tests-43%20passing-brightgreen)
![Status](https://img.shields.io/badge/status-active-success)
![License](https://img.shields.io/badge/license-none%20published-lightgrey)

<img src="docs/screenshots/site-demo.gif" alt="Tripwire site walkthrough: the fire-drill hook, the relay-race pipeline explainer, pulling a real recorded alarm, then guessing (and getting wrong) which answer the verifier should have rejected." width="100%">

<sub>Recorded from <a href="site/README.md"><code>site/</code></a>, a plain-language walkthrough of the findings below, built around real recorded data, not a live demo. No build step: <code>python -m http.server</code> from <code>site/</code>.</sub>

</div>

---

It runs a real 5-agent clinical-guidelines RAG pipeline through COALAI, a separate private LLM gateway project of mine (routing, budget caps, circuit breakers). Then it breaks the gateway on purpose, mid-request, and measures whether the pipeline fails safely or fails silently.

The RAG pipeline is the test workload, not the product. The harness, and what it found, is the point. COALAI itself isn't in this repo; it's the system under test, called only through its API (`DECISIONS.md` #5).

<table>
<tr>
<td width="62%" valign="top">

> **Headline result:** the pipeline's own verifier marked a confidently wrong clinical answer `VERIFIED` — right citation, wrong age bracket. A second, LLM-based verifier was added to catch exactly that. Its first version had real false positives of its own, measured and reported rather than hidden, traced to a weak judge model and fixed by swapping that model alone. Full story: [F6 → F8](#findings-the-actual-evidence). The honesty about the intermediate failure is the actual point of a reliability harness, not just the final fix.

</td>
<td width="38%">
<img src="docs/screenshots/site-spot-reveal.jpg" alt="A cracked green-to-red seal next to the text 'heuristic verifier: VERIFIED', showing the verifier approved the wrong answer above.">
</td>
</tr>
</table>

Multi-agent pipelines fan out several LLM calls per request. Two different things can go wrong, and most projects only test for one of them:

1. **Infrastructure fails** — a model provider goes down, a budget runs out. Does the pipeline fail cleanly, or hang/crash?
2. **The model is confidently wrong** — it cites the right source but misreads it. Nothing crashes; the answer is just silently incorrect.

Tripwire measures both, with real numbers, against a real gateway, using real (not fabricated) clinical guideline text. The rest of this README is the technical deep dive: how it's built, what it found, and what's deliberately out of scope.

---

## Contents

[Quickstart](#quickstart) · [Architecture](#architecture) · [Skills demonstrated](#skills-demonstrated) · [What's actually built](#whats-actually-built) · [What's not built](#whats-not-built-scoped-out-not-forgotten) · [Findings](#findings-the-actual-evidence) · [Repo layout](#repo-layout) · [License](#license)

## Quickstart

### 1. Run the test suite (no live services needed)

```powershell
pip install -r requirements.txt
pytest tests/ -q                       # 43 unit tests; the 4 embedding-retriever ones download small local models on first run
```

Everything above needs no live services (COALAI, Docker) — the embedding-retriever tests do fetch two small ONNX models from Hugging Face on first run only, then run fully offline.

### 2. Run it against a live pipeline

Needs COALAI (a separate, private project — not included here) running locally and a provisioned tenant key in `.env` (`TRIPWIRE_GATEWAY_URL`, `TRIPWIRE_GATEWAY_API_KEY`, `TRIPWIRE_GATEWAY_MODEL`):

```powershell
python eval/run_pipeline_eval.py                                # full 11-question live eval -> eval/results/pipeline_latest.json
python run_chaos_scenario.py scenarios/ollama_outage.yaml       # kills the Ollama container mid-query, measures recovery
python run_chaos_scenario.py scenarios/budget_exhaustion.yaml   # drains the tenant's budget mid-query, measures recovery
python run_chaos_scenario.py scenarios/network_partition.yaml  # cuts the gateway's network entirely, measures recovery
```

### 3. Dashboard (optional, needs Docker)

```powershell
python run_metrics_server.py        # exposes eval/results + trace store as Prometheus metrics on :9108
docker compose up -d                # brings up Prometheus (:9091) + Grafana (:3001, dashboard auto-provisioned)
```

---

## Architecture

```mermaid
flowchart TD
    Q[Question] --> P[Planner] --> R[Retriever] --> C[Conflict check] --> S[Synthesizer]
    S --> V[Heuristic verifier]
    V -. retry if rejected .-> S
    V --> SV[Semantic verifier]
    S -.-> GW[("COALAI gateway")]
    SV -.-> GW
    CH[Chaos harness] -- kills / drains / cuts --> GW
    GW --> OK[Fails loudly]
    GW --> BAD[Looks fine, wrong]

    style CH fill:#ff6a52,color:#000,stroke:#ff6a52
    style OK fill:#4fd68c,color:#000,stroke:#4fd68c
    style BAD fill:#ff6161,color:#000,stroke:#ff6161
```

Only the synthesizer and the semantic verifier actually call the gateway (dashed lines) — the planner is regex, the retriever is BM25, and the heuristic verifier is a zero-LLM-cost format check, so they're not shown calling out. Everything above the gateway is the **test workload** (the RAG pipeline); the chaos harness attacking it from outside, in orange, is the **actual deliverable**. The bottom outcome is the real finding (F6): nothing crashes, nothing errors, the pipeline just confidently gets the clinical fact wrong.

---

## Skills demonstrated

| Area | What's in this repo |
|---|---|
| Multi-agent orchestration | Custom 5-stage agent pipeline with a bounded self-correction retry loop — no LangChain/LlamaIndex, so every fault lands at a known, traceable point (`DECISIONS.md` #6). |
| LLM evaluation & LLM-as-judge | Hand-built eval harness (`eval/`), a heuristic verifier, and a second LLM-based semantic verifier whose own false-positive rate was measured (F7), root-caused to judge-model quality, and fixed by swapping only the judge model (F8) — not by tweaking the mechanism blindly. |
| Chaos / fault-injection engineering | Three real fault injectors against a live service — Docker container kill/restart, a direct reversible Postgres ledger write, and a Docker network partition — each with measured recovery time. The partition fault surfaced a meaningfully different failure shape (90s timeout hang vs. 14s fast failure) from the exact same underlying problem, see F10. |
| Observability | Prometheus `/metrics` exporter computed fresh from eval results + a SQLite trace store on every scrape, Grafana dashboard provisioned from JSON (not clicked together by hand, so it's reproducible from a clean checkout). |
| Systems reading before writing | Read COALAI's actual source (`accounting/service.py`, `gateway/schemas.py`) before writing any fault-injection SQL or cost-parsing code, to avoid acting on a wrong assumption about undocumented behavior (`DECISIONS.md` #13, #14). |
| Retrieval | BM25 lexical search with metadata-driven conflict/staleness detection (`supersedes`/`superseded_by`) instead of a blind top-k blend. A dense embedding + cross-encoder reranker path (`fastembed`, no torch) was built and measured against BM25 head-to-head rather than assumed better — see F9. |
| Test discipline & CI | 43 unit tests (mocked gateway failures, budget-fault and network-fault subprocess calls, verifier edge cases, a trace-store persistence check, a metrics-exporter check, real local-model retrieval comparisons), GitHub Actions regression gate on retrieval recall@k. |
| Infra scripting | `httpx` client against an OpenAI-compatible gateway API, `subprocess`-driven Docker control, raw `psql` for schema-level DB access with no admin API. |

---

## What's actually built

**The pipeline under test** (`src/tripwire/`): Planner → Retriever → Conflict/staleness check → Synthesizer → Verifier, with one bounded self-correction retry.
- Planner: heuristic (regex), not an LLM call — splits comparison-style queries into sub-questions.
- Retriever: BM25 lexical search (`rank_bm25`) over an 8-document corpus (6 synthetic, clearly labeled as such; 2 real USPSTF-sourced documents with `source_url` provenance) — the pipeline's default. An embedding + cross-encoder reranker alternative (`HybridRetriever`, `src/tripwire/embedding_retriever.py`) exists and was measured against BM25, not assumed better: tied at recall@3 (what the pipeline actually uses), a modest real gain at recall@1. Not wired in as the default since the measured gain doesn't show up at the k in use — see F9.
- Conflict check: deterministic, metadata-based (`supersedes`/`superseded_by` frontmatter) — flags when retrieval pulls both a guideline and the version it replaced.
- Synthesizer: drafts a cited answer via COALAI; gets the rejection reason fed back on retry.
- Verifier: heuristic, zero-LLM-cost — checks for fabricated citations, bare-citation non-answers, and that surfaced conflicts are actually addressed. **Cannot** check whether a citation's content actually supports the specific claim.
- Semantic verifier: an *additional* LLM call, gated to only run once the heuristic check already passes, that compares the draft's specific claim against the exact source text. Added in Stage 7 to catch what the heuristic structurally can't (see F6/F7 below).

**The harness** (`src/tripwire/chaos/`, `run_chaos_scenario.py`): three fault injectors, run against the live pipeline mid-request —
- Container stop/start (`docker_fault.py`): kills the Ollama provider container, polls until a real end-to-end query succeeds again. Measured: fails in **14s**, clear error.
- Budget drain (`budget_fault.py`): writes a synthetic ledger charge directly into COALAI's Postgres to exhaust the test tenant's budget, then reverses it. Measured: fails in **0.16s**, no wasted retry.
- Network partition (`network_fault.py`): disconnects the gateway container from its Docker network entirely (process stays alive, network doesn't), then reconnects it. A meaningfully worse failure shape for the same root problem: measured **90s** hang (the client's own timeout, not a fast rejection) vs. the container-kill fault's 14s. See F10.

**Eval + CI**: an 11-question hand-written eval set (`eval/qa_set.json`) — not the originally planned ~100; see `DECISIONS.md` #15 for why — plus a GitHub Actions gate that checks retrieval recall@k on every push. Chaos/live-pipeline checks are deliberately **not** in CI (no COALAI stack on the runner) — see `DECISIONS.md` #16.

**Trace store** (`src/tripwire/trace_store.py`): every individual question's run — answer, verified/retry history, latency, cost — persists to a real SQLite table, not just the latest run's flat JSON file, so `verified_rate` can be tracked across runs over time instead of being overwritten on each run.

**Monitoring** (`src/tripwire/metrics_server.py`, `docker-compose.yml`, `monitoring/`): a `/metrics` endpoint exposes eval results, retrieval recall@k, chaos recovery times, and the trace store's run history as Prometheus gauges, computed fresh on every scrape. `docker compose up -d` brings up Prometheus (scrapes it) and Grafana (reads from Prometheus, dashboard auto-provisioned from JSON — not clicked together by hand, so it's reproducible). Deliberately a separate stack from COALAI's own Prometheus/Grafana (different host ports), not another change to COALAI itself.

---

## What's not built (scoped out, not forgotten)

- No *per-provider* network fault (e.g. blocking only Groq/OpenRouter egress while Ollama stays reachable) — that needs a TLS-aware proxy with a DNS/hosts redirect, which is fragile to build and verify correctly without extensive live iteration. What's built instead is a full network partition (see F10) — a real, different, and now-measured fault, just not provider-scoped.

---

## Findings (the actual evidence)

Full detail, including exact model answers and source text, in [`docs/findings.md`](docs/findings.md).

| # | What | Result |
|---|---|---|
| F1 | Groundedness failure, intermittent | Same question, same retrieval: correct answer on one run, hallucinated negative on another. Heuristic verifier can't catch it (it isn't a format problem). |
| F2 | Malformed answer format | Model returned a bare citation marker (`[htn-2023] [1]`) as the entire answer — no actual sentence — despite retrieving the right source. Open, tracked as a synthesizer-prompt issue. |
| F3 | Conflict detection over-triggers at small corpus scale | BM25 pulls both the current and superseded guideline into top-3 even when the question already names one version, so the conflict check fires and forces both-sides framing unnecessarily. Not a correctness bug (answers stayed accurate) — logged as a refinement, not fixed. |
| F4 | Ollama container killed mid-pipeline | Fails cleanly in **13.97s** (no silent hang), recovers in **23.54s**. No corruption at any point. |
| F5 | Budget exhausted mid-pipeline | Fails in **0.16s**, no retry — COALAI distinguishes "definitely rejected" from "maybe transient" and doesn't waste time retrying a dead budget. |
| F6 | Real USPSTF aspirin question, real age-bracket rule | Model cited the right source but applied the 60+ "don't start" rule to a 55-year-old. Heuristic verifier marked it **VERIFIED** — citation was valid, so it had no way to know the content was wrong. |
| F7 | Added a semantic (LLM-judge) verifier to catch F6-class errors, re-ran the full eval | `verified_rate` dropped from **1.00 → 0.45**, `retry_rate` rose from **0.18 → 0.73**. Hand-checked every rejection: the judge caught the real F6 error, but also produced real false positives (rejecting correct answers) — traced to the judge call using the same weak local model as the synthesizer. The 1.00 "verified" rate before this included the confidently-wrong F6 answer, so trading it for visible false rejections was already a real improvement, just not a clean one. |
| F8 | Swapped only the judge model (Groq's `openai/gpt-oss-120b`, synthesizer unchanged), re-ran the same eval | `verified_rate` rose to **0.64**, `retry_rate` fell to **0.55**. Every rejection now carries precise, quoted reasoning instead of garbled false positives — one of them caught the exact original F6 pattern (60+ "don't start" rule misapplied to a 55-year-old) on the first draft. Confirms F7 was a judge-model-quality problem, not a design flaw in the verifier mechanism itself. |
| F9 | Measured an embedding+reranker retriever against BM25 instead of assuming it's better | Tied at recall@3 (**1.00 vs 1.00** — what the pipeline actually uses, confirming the original scoping call). At recall@1: **0.55 vs 0.45**, a real but modest gain with one regression alongside two wins, not a clean sweep. Built (`HybridRetriever`) but not switched in as the default, since the measured gain doesn't show up at the k in use. |
| F10 | Added a network-partition fault (container stays alive, network doesn't) and compared it to the container-kill fault | Fails in **90s** (client-side timeout, `ReadTimeout`) vs. the container-kill fault's **14s** clear error — same root problem ("gateway unreachable"), meaningfully worse failure shape. Side effect: COALAI's own background DB-reconciliation task failed too (DNS error) during the partition — a full partition's blast radius isn't limited to the request path a caller sees. |

The throughline: a format/citation-only Verifier will tell you a RAG pipeline is "working" right up until it confidently tells a 55-year-old the wrong thing about aspirin, and the harness that's supposed to measure reliability has to be honest about its own new failure mode too, not just the old one — and then actually fix it, not just note it.

---

## Tech stack

Python, `httpx`, `rank_bm25`, `pytest`, `pyyaml`. COALAI (FastAPI/Postgres/Redis/Ollama) as the unmodified system under test, called only through its OpenAI-compatible API. Docker CLI (via `subprocess`) and direct `psql` for fault injection — no admin API exists for either, so this project reads COALAI's own source first to confirm exact semantics before writing anything (`DECISIONS.md` #13, #14).

---

## Repo layout

<details>
<summary>Expand file tree</summary>

```
src/tripwire/
  agents/          planner, retriever, conflict_check, synthesizer, verifier, semantic_verifier
  chaos/           docker_fault.py, budget_fault.py, network_fault.py, scenario_runner.py
  metrics_server.py  Prometheus /metrics exporter (eval results + trace store)
  corpus.py        guideline loader (YAML frontmatter + markdown body)
  retrieval.py     BM25Retriever
  embedding_retriever.py  EmbeddingRetriever, HybridRetriever (fastembed, opt-in)
  trace_store.py   SQLite record of every pipeline run
  gateway_client.py  COALAI API client
  pipeline.py      wires the 5 agents + retry loop together
data/guidelines/   8 guideline documents (6 synthetic, 2 real USPSTF-sourced)
eval/              qa_set.json, run_*_eval.py, run_retriever_comparison.py, check_regression.py, results/
scenarios/         chaos scenario YAML configs
monitoring/        Prometheus scrape config + Grafana provisioning/dashboard
docker-compose.yml  Prometheus + Grafana (separate from COALAI's own)
tests/             43 unit tests
docs/findings.md   full evidence log (F1-F10)
DECISIONS.md       running decision log with reasoning for every nontrivial call
OPEN_QUESTIONS.md  what's still unresolved
```

</details>

---

## License

No license file exists in this repo, so none is granted — all rights reserved by default.

<div align="center">

<sub>A portfolio project, not a package meant for reuse. Built by <a href="https://github.com/ARYANRAJ1121">Aryan Raj</a>.</sub>

</div>
