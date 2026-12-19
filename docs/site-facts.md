# Site facts (ground truth for the Tripwire website)

Every claim the site makes must trace to a row here. Verified against the repo at commit `d8e3ced` on 2026-12-17, by actually running the test suite and regression gate, and reading the referenced files directly (not from memory of earlier sessions).

## Repo-level facts

| Claim | Proof |
|---|---|
| Repo: `https://github.com/ARYANRAJ1121/Tripwire` | `git remote -v` |
| No license file exists | `ls LICENSE*` -> not found. **Site must not call this open source or state any license.** All rights reserved by default. |
| Python 3.11, `pip install -r requirements.txt` | `.github/workflows/ci.yml`, `requirements.txt` |
| Dependencies: `httpx`, `rank-bm25`, `pyyaml`, `pytest`, `fastembed`, `numpy`, `prometheus-client` | `requirements.txt` (verbatim) |
| CI runs on every push/PR: unit tests, a retrieval regression gate, and a live chaos-proxy fault-injection gate (fake local upstream, no real network) | `.github/workflows/ci.yml` (three steps: `pytest tests/ -q`, `eval/check_regression.py`, `eval/check_chaos_proxy.py`) |
| CI does **not** run the three COALAI-infrastructure chaos scenarios or the full live pipeline (no COALAI stack on the runner) | `DECISIONS.md` #16, confirmed absent from `.github/workflows/ci.yml` |
| 55 unit tests, all passing | Ran `pytest tests/ -q` myself just now: `55 passed in 30.56s` |
| Retrieval regression gate passes: recall@k = 1.00 (threshold 0.85, 33 questions) | Ran `python eval/check_regression.py` myself just now: `OK: recall@k = 1.00, meets threshold 0.85` |
| Chaos proxy fault-injection gate passes | Ran `python eval/check_chaos_proxy.py` myself just now: `OK: chaos proxy fault injection (pass-through, error, truncate, delay, stall) all behave as advertised` |
| Test files (13): budget-fault, chaos-proxy, check-regression, conflict-check, corpus, embedding-retriever, metrics-server, network-fault, pipeline-resilience, retrieval, semantic-verifier, trace-store, verifier | `ls tests/` |

## Pipeline (the test workload)

| Claim | Proof |
|---|---|
| 5 agents: Planner, Retriever, Conflict check, Synthesizer, Verifier, plus an added Semantic verifier (6 modules total, 5-stage pipeline + 1 bounded retry agent) | `src/tripwire/agents/`: `planner.py`, `retriever.py`, `conflict_check.py`, `synthesizer.py`, `verifier.py`, `semantic_verifier.py` |
| No LangChain/LlamaIndex | `DECISIONS.md` #6, confirmed no such import in `requirements.txt` or source |
| Planner is heuristic (regex), not an LLM call | `README.md` "What's actually built", confirmed by reading `src/tripwire/agents/planner.py` |
| Retriever is BM25 (`rank_bm25`) by default; an embedding+reranker (`fastembed`, no torch) alternative exists, measured not assumed, not wired in as default | `src/tripwire/retrieval.py`, `src/tripwire/embedding_retriever.py`, `docs/findings.md` F9, `DECISIONS.md` #26 |
| Heuristic verifier cannot check whether cited content supports the specific claim; a second, gated LLM-based semantic verifier was added to close that gap | `docs/findings.md` F6, F7, F8; `DECISIONS.md` #17-19 |
| Semantic verifier fails closed on unparseable judge output (never silently passes) | `DECISIONS.md` #18 |
| System under test is COALAI, a separate, private, unmodified (via API only) LLM gateway project of the author's — not part of this repo, not published | `DECISIONS.md` #5. **Site must not link to or imply access to COALAI's source.** |

## Corpus and eval set

| Claim | Proof | Caveat |
|---|---|---|
| Corpus is **8** guideline documents, not 9 | `ls data/guidelines/ \| wc -l` -> 8, verified by listing filenames | **README currently says "9-document corpus" — this is a stale/wrong number in the README itself, found while fact-checking for the site. The site must use the correct count (8), not copy the README's number.** |
| Of those 8: 2 are real, USPSTF-sourced (have `source_url` in frontmatter): `aspirin-2016.md`, `aspirin-2022.md`. The other 6 are synthetic, clearly labeled as such | `grep -l source_url data/guidelines/*.md` |
| Eval set is 33 hand-written questions (expanded from an original 11), not the originally-planned ~100 | `python -c "import json; print(len(json.load(open('eval/qa_set.json'))))"` -> 33; reasoning in `DECISIONS.md` #15 |

## Chaos fault injectors (3 total, all run against the real, live COALAI gateway)

| Fault | Result file | Exact numbers | Caveat |
|---|---|---|---|
| Container kill (`docker_fault.py`): kills the Ollama provider container mid-request | `eval/results/chaos_ollama_outage_v1.json`, first committed 2026-12-05 | Fails in **13.97s** (`HTTPStatusError`), recovers in **23.54s**, post-recovery OK | None — clean run |
| Budget exhaustion (`budget_fault.py`): writes a synthetic ledger charge directly into COALAI's Postgres to drain the test tenant's budget, reverses it after | `eval/results/chaos_budget_exhaustion_v1.json`, first committed 2026-12-05 | Fails in **0.16s** (`HTTPStatusError`), recovers in **25.47s**, post-recovery OK | None — clean run |
| Network partition (`network_fault.py`): `docker network disconnect`/`connect` on the gateway container — process stays alive, network does not | `eval/results/chaos_network_partition_v1.json`, first committed 2026-12-11 | Fails in **90.0s** (`ReadTimeout` — the client's own timeout, not a fast rejection), recovers in **4.4s**, post-recovery OK | `pre_fault_ok: false` in this run — **not** caused by the fault itself. Caused by Groq's free-tier rate limit being hit by a concurrent eval run in the same session (confirmed via COALAI's own logs: `429 Too Many Requests`). Documented honestly in `docs/findings.md` F10. The site must carry this caveat if it shows this run, not hide it. |
| Side effect found during the network-partition run: COALAI's own background DB-reconciliation task also failed (DNS resolution error), independent of the request path a caller sees | `docs/findings.md` F10 | A real, additional finding — a full network partition's blast radius isn't limited to what the calling pipeline observes |

## The headline finding (F6 -> F7 -> F8)

| Claim | Proof |
|---|---|
| Real USPSTF aspirin question: a 55-year-old, 12% 10-year CV risk, asking about daily low-dose aspirin | `eval/qa_set.json` q10; full text and source quote in `docs/findings.md` F6 |
| Model cited the correct source (`aspirin-2022`) but misapplied the 60+ "don't start" rule to a 55-year-old (who falls in the 40-59 "individualize" bracket) | `docs/findings.md` F6, exact model answer quoted verbatim |
| The heuristic verifier marked this answer **VERIFIED** — it only checks citation validity, format, and conflict-surfacing, not whether the cited text supports the specific claim | `docs/findings.md` F6; verifier logic in `src/tripwire/agents/verifier.py` |
| Adding a semantic (LLM-judge) verifier and re-running the full 11-question eval: `verified_rate` dropped from 1.00 to 0.45, `retry_rate` rose from 0.18 to 0.73 — real, reported false positives from a weak local judge model, not a clean win | `eval/results/pipeline_v1.json` (verified_rate 0.4545, retry_rate 0.7273, first committed 2026-12-05); reasoning in `docs/findings.md` F7 |
| Swapping only the judge model (to Groq's `openai/gpt-oss-120b`, synthesizer unchanged) and re-running: `verified_rate` rose to 0.64, `retry_rate` fell to 0.55 | `eval/results/pipeline_v2_groq_judge.json` (verified_rate 0.6364, retry_rate 0.5455, judge_model `openai/gpt-oss-120b`, avg_latency_s 36.37, first committed 2026-12-05); reasoning in `docs/findings.md` F8 |
| **This is the representative, clean "Results" number for the site.** A later run in this repo (`eval/results/pipeline_latest.json`, 2026-12-11, verified_rate 0.18) reflects a degraded run that hit Groq's free-tier rate limit mid-eval — a real, disclosed constraint, not a regression in the pipeline. The site must use the F8 numbers above as the headline result, and may mention the rate-limit caveat in the "what's not covered" section, but must not present 0.18 as the current/typical result. | Both files inspected directly; dates from `git log --follow` |

## Retrieval comparison (F9)

| Claim | Proof |
|---|---|
| BM25 vs. embedding+reranker (`HybridRetriever`), measured head-to-head, not assumed | `eval/results/retriever_comparison.json`, first committed 2026-12-11 (same commit as the trace-store/embeddings feature) |
| Tied at recall@3 (1.00 vs 1.00) — the k the pipeline actually uses | `retriever_comparison.json` `by_k["3"]` |
| At recall@1: BM25 0.4545 (5/11), Hybrid 0.5455 (6/11) — a real but modest gain, one regression alongside two wins, not a clean sweep | `retriever_comparison.json` `by_k["1"]`, cross-checked against `docs/findings.md` F9 |
| Not switched in as the pipeline default, since the measured gain doesn't show up at k=3 | `DECISIONS.md` #26 |

## Decision log and roadmap

| Claim | Proof |
|---|---|
| 30 logged engineering decisions with reasoning, each with a Status column (Final / Superseded / Open) | `DECISIONS.md`, table rows 1-30 |
| 3 open questions logged, 2 already resolved, 1 (corpus provenance detail) marked non-blocking | `OPEN_QUESTIONS.md` |
| "What's not built": a true per-provider network fault (blocking only Groq/OpenRouter while Ollama stays reachable) would need a TLS-aware proxy + DNS/hosts redirect — scoped out as too fragile to build and verify without extensive live iteration; a full network partition was built instead (F10) | `README.md` "What's not built", `DECISIONS.md` #28 |

## Monitoring

| Claim | Proof |
|---|---|
| A `/metrics` Prometheus exporter, computed fresh from eval results + SQLite trace store on every scrape (no caching) | `src/tripwire/metrics_server.py` |
| A separate Prometheus + Grafana stack from COALAI's own monitoring (different host ports: 9091/3001 here) | `docker-compose.yml`, `monitoring/`, `DECISIONS.md` #30 |
| Grafana dashboard is auto-provisioned from a committed JSON file, not clicked together by hand | `monitoring/grafana/provisioning/`, `monitoring/grafana/dashboards/tripwire.json` |

## Explicitly not claimed (hard constraints for the site)

- Not open source, no stated license (none exists in the repo).
- Not a medical product and has no clinical validity — the clinical RAG pipeline is a test workload for the chaos harness, not a deliverable. Requires a clear non-medical-advice note.
- Not affiliated with or endorsed by USPSTF, Groq, Meta (Llama), Docker, Grafana Labs, or any other named provider — these are named only where the repo actually uses them.
- No customers, no testimonials, no "trusted by," no benchmarks against other tools (none exist in the repo).
- COALAI itself is out of scope for the site to describe in detail beyond "an existing LLM gateway, used unmodified via its API" (`DECISIONS.md` #5) — it's a separate, private project.

## 2026-12-17 redesign addendum

The site was rewritten end to end into a six-screen scroll story (`site/index.html`) with
a WebGL corridor animation and a "spot the wrong answer" interaction, plus a separate
`site/proof.html` holding the original dense engineer-facing content (stat cards, tables,
decision cards, raw JSON, code blocks) unchanged. No new numeric claim was introduced:
every figure on the new story page (13.97s / 23.54s, 0.16s / 25.47s, 90.0s / 4.4s,
1.00 / 0.45 / 0.64, 11 questions, 43 tests) is the same figure already verified above,
reused, not recomputed. The redesign also fixed two pre-existing WCAG AA contrast
failures found during the rewrite: `--text-dimmer` (small mono labels, footer notes)
measured 4.03:1 dark / 4.10:1 light, below the 4.5:1 threshold, and the selected
fault-scenario tab used white text on the raw `--accent` orange at 2.82:1. Both now use
already-audited passing tokens (`--text-dimmer` raised to 4.91:1 dark / 4.93:1 light;
the tab reuses `--accent-btn`, already at 4.88:1 dark / 5.29:1 light).
