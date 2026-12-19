<div align="center">

<img src="docs/assets/hero.svg" alt="Tripwire: a fire drill for AI pipelines" width="100%">

<br><br>

**A chaos-testing harness for multi-agent LLM pipelines: real faults, a verifier that gets caught lying to itself, and the honest numbers for both.**

<br>

[![CI](https://github.com/ARYANRAJ1121/Tripwire/actions/workflows/ci.yml/badge.svg)](https://github.com/ARYANRAJ1121/Tripwire/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.11-blue)
![Tests](https://img.shields.io/badge/tests-55%20passing-brightgreen)
![Status](https://img.shields.io/badge/status-active-success)
![License](https://img.shields.io/badge/license-none%20published-lightgrey)

[**Quickstart**](#quickstart) &nbsp;·&nbsp; [**Architecture**](#how-a-question-moves-through-the-pipeline) &nbsp;·&nbsp; [**Findings**](#verified-so-far) &nbsp;·&nbsp; [**Bring your own agent**](#bring-your-own-agent) &nbsp;·&nbsp; [**Repo layout**](#repo-layout)

</div>

<br>

## Break it yourself.

It runs a real 5-agent clinical-guidelines RAG pipeline through COALAI, a separate private LLM gateway project of mine (routing, budget caps, circuit breakers). Point the harness at it and it kills the provider, drains the budget, or cuts the network, mid-request, on purpose.

```bash
python run_chaos_scenario.py scenarios/ollama_outage.yaml
```

Real measured result (F4): fails cleanly in **13.97s**, recovers in **23.54s**. No hang, no silent failure, no corruption. The RAG pipeline is the test workload, not the product — the harness, and what it found, is the point. COALAI itself isn't in this repo; it's the system under test, called only through its API (`DECISIONS.md` #5).

<br>

## What this harness actually does

<table>
<tr>
<td width="33%" valign="top">

### Breaks it for real
Three fault injectors against a live service: container kill, budget drain, network partition. Each with a measured recovery time, not an estimate.

</td>
<td width="33%" valign="top">

### Catches a verifier lying to itself
The pipeline's own heuristic verifier marked a wrong clinical answer `VERIFIED`. A second, LLM-judge verifier was added, measured, found to have real false positives of its own, and fixed by swapping only the judge model.

</td>
<td width="33%" valign="top">

### Measures before swapping
An embedding + cross-encoder reranker retriever was built and measured against BM25 head-to-head instead of assumed better — tied at the k the pipeline actually uses.

</td>
</tr>
</table>

<br>

## How a question moves through the pipeline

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

Only the synthesizer and the semantic verifier actually call the gateway (dashed lines) — the planner is regex and the retriever is BM25, so they're not shown calling out. The chaos harness attacks the gateway from outside; the outcome is either a clear, fast failure, or the real finding: a confident wrong answer that looks fine.

<br>

## Verified so far

| What | How it was checked |
|---|---|
| Unit tests | **55** tests, no external services needed (4 embedding-retriever tests fetch small local ONNX models once; the chaos proxy's 12 tests, including a live SSE stream cut mid-event and the optional proxy-token auth gate, run against a fake local upstream) |
| Container-kill fault | A live Ollama container, actually killed: fails in **13.97s**, recovers in **23.54s** |
| Budget-exhaustion fault | A real ledger write against COALAI's Postgres: fails in **0.16s**, no wasted retry |
| Network-partition fault | A real Docker network disconnect: **90s** client timeout vs. the container-kill fault's 14s for the same root problem |
| Heuristic verifier alone | Full 11-question eval (the set at the time): `verified_rate` **1.00** — including one confidently wrong answer it missed |
| + weak semantic verifier | Re-ran the same eval: `verified_rate` dropped to **0.45**, with real false positives of its own |
| + stronger judge model | Re-ran again, judge model swapped alone: `verified_rate` **0.64**, caught the original error every time |
| BM25 vs. embedding + reranker | Measured head-to-head: tied at recall@3 (**1.00 vs 1.00**), the k the pipeline actually uses |

These checks ran against a real COALAI gateway and real (not fabricated) clinical guideline text. One disclosed caveat: a later full-eval rerun (2026-12-11) was degraded by an unrelated Groq rate limit, not by the pipeline itself — see [`docs/findings.md`](docs/findings.md).

<details>
<summary><b>Show the full F1–F10 findings log</b></summary>

<br>

| # | What | Result |
|---|---|---|
| F1 | Groundedness failure, intermittent | Same question, same retrieval: correct answer on one run, hallucinated negative on another. Heuristic verifier can't catch it (it isn't a format problem). |
| F2 | Malformed answer format | Model returned a bare citation marker (`[htn-2023] [1]`) as the entire answer — no actual sentence — despite retrieving the right source. Open, tracked as a synthesizer-prompt issue. |
| F3 | Conflict detection over-triggers at small corpus scale | BM25 pulls both the current and superseded guideline into top-3 even when the question already names one version, so the conflict check fires and forces both-sides framing unnecessarily. Not a correctness bug (answers stayed accurate) — logged as a refinement, not fixed. |
| F4 | Ollama container killed mid-pipeline | Fails cleanly in **13.97s** (no silent hang), recovers in **23.54s**. No corruption at any point. |
| F5 | Budget exhausted mid-pipeline | Fails in **0.16s**, no retry — COALAI distinguishes "definitely rejected" from "maybe transient" and doesn't waste time retrying a dead budget. |
| F6 | Real USPSTF aspirin question, real age-bracket rule | Model cited the right source but applied the 60+ "don't start" rule to a 55-year-old. Heuristic verifier marked it **VERIFIED** — citation was valid, so it had no way to know the content was wrong. |
| F7 | Added a semantic (LLM-judge) verifier to catch F6-class errors, re-ran the full eval | `verified_rate` dropped from **1.00 → 0.45**, `retry_rate` rose from **0.18 → 0.73**. Hand-checked every rejection: the judge caught the real F6 error, but also produced real false positives (rejecting correct answers) — traced to the judge call using the same weak local model as the synthesizer. |
| F8 | Swapped only the judge model (Groq's `openai/gpt-oss-120b`, synthesizer unchanged), re-ran the same eval | `verified_rate` rose to **0.64**, `retry_rate` fell to **0.55**. Every rejection now carries precise, quoted reasoning instead of garbled false positives — one of them caught the exact original F6 pattern on the first draft. Confirms F7 was a judge-model-quality problem, not a design flaw in the verifier mechanism itself. |
| F9 | Measured an embedding+reranker retriever against BM25 instead of assuming it's better | Tied at recall@3 (**1.00 vs 1.00** — what the pipeline actually uses, confirming the original scoping call). At recall@1: **0.55 vs 0.45**, a real but modest gain with one regression alongside two wins, not a clean sweep. Built (`HybridRetriever`) but not switched in as the default. |
| F10 | Added a network-partition fault (container stays alive, network doesn't) and compared it to the container-kill fault | Fails in **90s** (client-side timeout, `ReadTimeout`) vs. the container-kill fault's **14s** clear error — same root problem, meaningfully worse failure shape. Side effect: COALAI's own background DB-reconciliation task failed too (DNS error) during the partition. |

The throughline: a format/citation-only verifier will tell you a RAG pipeline is "working" right up until it confidently tells a 55-year-old the wrong thing about aspirin, and the harness that's supposed to measure reliability has to be honest about its own new failure mode too, not just the old one — and then actually fix it, not just note it.

</details>

<br>

## Quickstart

### 1. Run the test suite (no live services needed)

```powershell
pip install -r requirements.txt
pytest tests/ -q                       # 55 unit tests; the 4 embedding-retriever ones download small local models on first run
```

Everything above needs no live services (COALAI, Docker) — the embedding-retriever tests do fetch two small ONNX models from Hugging Face on first run only, then run fully offline.

### 2. Run it against a live pipeline

Needs COALAI (a separate, private project — not included here) running locally and a provisioned tenant key in `.env` (`TRIPWIRE_GATEWAY_URL`, `TRIPWIRE_GATEWAY_API_KEY`, `TRIPWIRE_GATEWAY_MODEL`):

```powershell
python eval/run_pipeline_eval.py                                # full 33-question live eval -> eval/results/pipeline_latest.json
python run_chaos_scenario.py scenarios/ollama_outage.yaml       # kills the Ollama container mid-query, measures recovery
python run_chaos_scenario.py scenarios/budget_exhaustion.yaml   # drains the tenant's budget mid-query, measures recovery
python run_chaos_scenario.py scenarios/network_partition.yaml  # cuts the gateway's network entirely, measures recovery
```

### 3. Dashboard (optional, needs Docker)

```powershell
python run_metrics_server.py        # exposes eval/results + trace store as Prometheus metrics on :9108
docker compose up -d                # brings up Prometheus (:9091) + Grafana (:3001, dashboard auto-provisioned)
```

<br>

## Bring your own agent

The three fault injectors above work by reaching directly into COALAI's own Docker container and Postgres ledger — that only works because COALAI is this project's own system under test. You can't do that to someone else's infrastructure.

For a third party who wants to chaos-test *their own* OpenAI-compatible agent, the honest equivalent is a drop-in proxy (`src/tripwire/chaos_proxy.py`): point your existing client's `base_url` at it instead of your real provider, nothing else changes. With no special header it's a pure pass-through — safe to leave wired in permanently — and it never inspects or stores your API key, only relays whatever `Authorization` header your client already sends. Add one header per request to turn on a fault:

```powershell
python -m tripwire.chaos_proxy --upstream https://api.openai.com/v1 --port 9109
```

```
X-Tripwire-Fault: delay:5        # hold the request open 5s, then forward it normally
X-Tripwire-Fault: error:503      # return a synthetic error, never forward upstream
X-Tripwire-Fault: truncate:80    # forward live, then cut the stream after 80 bytes and close
X-Tripwire-Fault: stall:80:5     # forward 80 bytes, then hang for 5s before closing
```

The proxy always forwards the upstream response as a live byte stream rather than buffering it first, so a real `"stream": true` SSE completion is relayed chunk by chunk exactly as the client would see it from the real provider — and `truncate`/`stall` cut that live stream mid-flight, reproducing a connection that dies or freezes partway through a response an agent has already started rendering, not just a short buffered reply.

By default the proxy is fully open, for local/trusted use. If you're exposing it beyond that, start it with `--token SECRET` (or `TRIPWIRE_PROXY_TOKEN`) and callers must present it as a separate `X-Tripwire-Proxy-Token` header — a wrong or missing token gets `401` before anything is forwarded. This is a plain shared secret, not real auth infrastructure: it only protects the proxy itself, not whatever real provider key clients send through it, and it's visible in plaintext without TLS, which the proxy doesn't terminate — put it behind a reverse proxy for that.

Every request is logged to `eval/results/chaos_proxy_log.jsonl` (fault, upstream status, latency), so a run leaves the same kind of evidence trail as the other three fault injectors. Covered by 12 of the 55 unit tests, including a real SSE fake-upstream stream cut mid-event and the token-auth gate — no real provider or network access needed to verify any of it. A live end-to-end run of this proxy (not just its unit tests) is also a GitHub Actions CI gate (`eval/check_chaos_proxy.py`), so a real regression in fault behavior fails CI. This is still minimal: one request at a time, and the token gate is opt-in, not on by default.

<br>

## Under the hood

<details>
<summary><b>The three fault injectors</b></summary>

<br>

- **Container stop/start** (`docker_fault.py`): kills the Ollama provider container, polls until a real end-to-end query succeeds again. Measured: fails in **14s**, clear error.
- **Budget drain** (`budget_fault.py`): writes a synthetic ledger charge directly into COALAI's Postgres to exhaust the test tenant's budget, then reverses it. Measured: fails in **0.16s**, no wasted retry.
- **Network partition** (`network_fault.py`): disconnects the gateway container from its Docker network entirely (process stays alive, network doesn't), then reconnects it. Measured **90s** hang vs. the container-kill fault's 14s for the same root problem — see F10.

</details>

<details>
<summary><b>Eval, CI, and what's deliberately not in CI</b></summary>

<br>

A 33-question hand-written eval set (`eval/qa_set.json`, expanded from an original 11) — still not the originally planned ~100; see `DECISIONS.md` #15 for why — plus a GitHub Actions gate that checks retrieval recall@k on every push (currently **1.00**). CI also now runs a live fault-injection gate against the chaos proxy (`eval/check_chaos_proxy.py`, fake local upstream, no real network) that fails the build if error/truncate/delay/stall stop behaving as documented. What's still deliberately **not** in CI is the full live-pipeline eval and the three COALAI-infrastructure fault injectors (container kill, budget drain, network partition) — none of those run without a real COALAI stack, which the runner doesn't have — see `DECISIONS.md` #16.

</details>

<details>
<summary><b>Trace store and monitoring</b></summary>

<br>

- **Trace store** (`src/tripwire/trace_store.py`): every individual question's run — answer, verified/retry history, latency, cost — persists to a real SQLite table, not just the latest run's flat JSON file, so `verified_rate` can be tracked across runs over time instead of being overwritten on each run.
- **Monitoring** (`src/tripwire/metrics_server.py`, `docker-compose.yml`, `monitoring/`): a `/metrics` endpoint exposes eval results, retrieval recall@k, chaos recovery times, and the trace store's run history as Prometheus gauges, computed fresh on every scrape. `docker compose up -d` brings up Prometheus and Grafana (dashboard auto-provisioned from JSON, not clicked together by hand). Deliberately a separate stack from COALAI's own (different host ports).

</details>

<details>
<summary><b>What's not built (scoped out, not forgotten)</b></summary>

<br>

No *per-provider* network fault (e.g. blocking only Groq/OpenRouter egress while Ollama stays reachable) — that needs a TLS-aware proxy with a DNS/hosts redirect, which is fragile to build and verify correctly without extensive live iteration. What's built instead is a full network partition (see F10) — a real, different, and now-measured fault, just not provider-scoped.

</details>

<br>

## Skills demonstrated

| Area | What's in this repo |
|---|---|
| Multi-agent orchestration | Custom 5-stage agent pipeline with a bounded self-correction retry loop — no LangChain/LlamaIndex, so every fault lands at a known, traceable point (`DECISIONS.md` #6). |
| LLM evaluation & LLM-as-judge | Hand-built eval harness (`eval/`), a heuristic verifier, and a second LLM-based semantic verifier whose own false-positive rate was measured, root-caused to judge-model quality, and fixed by swapping only the judge model — not by tweaking the mechanism blindly. |
| Chaos / fault-injection engineering | Three real fault injectors against a live service — Docker container kill/restart, a direct reversible Postgres ledger write, and a Docker network partition — each with measured recovery time. |
| Observability | Prometheus `/metrics` exporter computed fresh from eval results + a SQLite trace store on every scrape, Grafana dashboard provisioned from JSON. |
| Systems reading before writing | Read COALAI's actual source (`accounting/service.py`, `gateway/schemas.py`) before writing any fault-injection SQL or cost-parsing code, to avoid acting on a wrong assumption about undocumented behavior (`DECISIONS.md` #13, #14). |
| Retrieval | BM25 lexical search with metadata-driven conflict/staleness detection instead of a blind top-k blend. A dense embedding + cross-encoder reranker path (`fastembed`, no torch) was built and measured against BM25 head-to-head rather than assumed better. |
| Test discipline & CI | 55 unit tests, GitHub Actions gates on retrieval recall@k and live chaos-proxy fault injection. |
| Infra scripting | `httpx` client against an OpenAI-compatible gateway API, `subprocess`-driven Docker control, raw `psql` for schema-level DB access with no admin API. |

<br>

## Tech stack

Python, `httpx`, `rank_bm25`, `pytest`, `pyyaml`. COALAI (FastAPI/Postgres/Redis/Ollama) as the unmodified system under test, called only through its OpenAI-compatible API. Docker CLI (via `subprocess`) and direct `psql` for fault injection — no admin API exists for either, so this project reads COALAI's own source first to confirm exact semantics before writing anything (`DECISIONS.md` #13, #14).

<br>

## Repo layout

<details>
<summary><b>Expand file tree</b></summary>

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
  chaos_proxy.py   drop-in HTTP proxy for chaos-testing someone else's agent (no COALAI needed)
  pipeline.py      wires the 5 agents + retry loop together
data/guidelines/   8 guideline documents (6 synthetic, 2 real USPSTF-sourced)
eval/              qa_set.json (33 questions), run_*_eval.py, run_retriever_comparison.py, check_regression.py, check_chaos_proxy.py, results/
scenarios/         chaos scenario YAML configs
monitoring/        Prometheus scrape config + Grafana provisioning/dashboard
docker-compose.yml  Prometheus + Grafana (separate from COALAI's own)
tests/             55 unit tests
docs/findings.md   full evidence log (F1-F10)
DECISIONS.md       running decision log with reasoning for every nontrivial call
OPEN_QUESTIONS.md  what's still unresolved
```

</details>

<br>

## License

No license file exists in this repo, so none is granted — all rights reserved by default.

<sub>Tripwire is an independent portfolio project. It is not affiliated with or endorsed by any model or gateway vendor it was tested against.</sub>
