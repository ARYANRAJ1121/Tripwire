# Findings log

Each entry: what broke, how it was found, status, fix (once applied).

## F1 — groundedness failure on paraphrased query (Stage 1, live eval, q8)

**Found:** `eval/run_baseline_eval.py --live`, question q8 ("What statin intensity is recommended for a patient with LDL 140 and high cardiovascular risk?"). The source document (`lipid-2022`) was correctly retrieved and explicitly states "high-intensity statin" for this exact case. The model answered "There is no statin intensity level mentioned in the excerpts" — a hallucinated negative despite the answer being present in the retrieved, cited text.

**Why it matters:** this is precisely the failure mode Verifier (Stage 2/3) is supposed to catch — an answer that ignores grounding text it was given. A baseline single-pass system has no check for this at all.

**Status:** open — and confirmed **intermittent**: re-running the identical question on a later eval run produced the correct, grounded answer ("high-intensity statin, per [lipid-2022]"). `llama3.2:3b` is unseeded, so the same question can pass or fail groundedness on different runs. This is arguably a stronger justification for a Verifier agent than a deterministic bug would be — a system that's right 9 times out of 10 on the same question has no way to catch the 1 failure without a re-check step.

## F2 — malformed/unhelpful answer format (Stage 1, live eval, q2)

**Found:** same eval run, q2. Model returned `[htn-2023] [1]` as the entire answer — a bare citation marker, not an actual sentence answering the question, despite the correct source being retrieved.

**Why it matters:** `llama3.2:3b` is a small model and may need a stricter output format instruction or a larger/different model for the synthesizer role specifically. Worth re-testing once the Synthesizer agent (Stage 2) has its own, more constrained prompt rather than the single combined baseline prompt.

**Status:** open, tracked for Stage 2.

## F3 — conflict detection over-triggers at small corpus scale (Stage 2, live eval, q1/q2)

**Found:** `eval/run_pipeline_eval.py`. q1 and q2 each ask about *one specific* version of the hypertension guideline ("per the 2018 guideline" / "per the current guideline"), but BM25 retrieval still pulls both `htn-2018` and `htn-2023` into the top-3 (they're lexically similar), so the metadata-based conflict check fires and the Synthesizer dutifully explains both versions even though the user asked about one.

**Why it matters:** not a correctness bug — the answers were still accurate and verified — but it's a real signal that conflict-surfacing needs to check whether the query already disambiguates the version before forcing both-sides framing, or retrieval needs to filter by requested version/year first. Logged as a Stage 3+ refinement, not fixed yet.

**Status:** open.

## Verifier retry loop fired and corrected itself (Stage 2, live eval, q4/q6)

**Found:** `retry_rate: 0.25` — 2 of 8 questions (q4, q6) failed the heuristic Verifier on the first pass and were regenerated with the rejection reason fed back to the Synthesizer, after which they passed. This is the first direct evidence the self-correction loop (the actual mechanism the whole project depends on) does something, not just that it's wired up.

**Status:** working as designed. Exact rejection reasons are in `eval/results/pipeline_v1.json` per-row (`verify_reasons` is only populated on the final attempt when still unverified; intermediate rejection reasons aren't currently logged — worth adding before Stage 4, so the chaos harness's "did it recover correctly" check has the full retry history, not just the final one).

## F1 persists through Stage 2 — heuristic Verifier cannot catch it (q8)

**Found:** same eval run, q8. The pipeline's heuristic Verifier passed the answer ("recommended statin intensity is a **medium**-intensity statin") even though the source document explicitly says **high-intensity** for this exact case (LDL>130, risk>20%). The heuristic Verifier only checks citation validity, answer format, and conflict-surfacing — none of those catch a wrong value that's still well-formatted and correctly cited.

**Why it matters:** this confirms, with a second data point, that F1 is a real and distinct failure class from F2/F3 — fixing format and conflict-surfacing (which Stage 2 did) does not fix semantic groundedness. A model-based verification step (asking a model "does this answer's claim match this exact source text") is needed to actually close F1, not just a stricter heuristic.

**Status:** open, confirmed twice now. Candidate for Stage 3.

## F4 — first real chaos result: Ollama outage, measured MTTR (Stage 4)

**Scenario:** `run_chaos_scenario.py scenarios/ollama_outage.yaml` — stop the `coalai_ollama` container mid-pipeline, observe the failure, restart it, measure time until a real query succeeds again. Full result in `eval/results/chaos_ollama_outage_v1.json`.

**Result:**
- Pre-fault: pipeline worked normally.
- During fault: failed cleanly (`HTTPStatusError`, not a hang) after **13.97s**. This tenant's key only allows `llama3.2:3b` (no second provider configured), so COALAI had no fallback target — the 14s is most likely its own retry/backoff before giving up, not an instant failure.
- Recovery: **23.54s** from container restart until a real end-to-end query succeeded again (container-level "healthy" alone is not the same as "the app can actually serve a request" — this measures the latter).
- No silent corruption: the system either worked correctly or failed with a clear error at every point measured. Nothing was wrong-but-confident.

**Why it matters:** this is the first number in the whole project that actually answers the question the project exists to answer — "does this survive a real failure." It does, for this specific fault type and this specific tenant config. Open question this raises: how much of the 13.97s and 23.54s is COALAI's own retry logic vs. this project's client timeout/polling settings — worth a second run with COALAI's reliability logs checked directly, not just the client-side number, before trusting this as "the" MTTR number.

**Status:** one data point. Next: a scenario with a second provider configured (so fallback has somewhere to go), and a network-fault/budget-drain injector, to see if MTTR is better or worse for different fault types.

## F5 — budget exhaustion fails near-instantly, unlike a provider outage (Stage 5)

**Scenario:** `run_chaos_scenario.py scenarios/budget_exhaustion.yaml` — insert a synthetic ledger charge that pushes the `tripwire` tenant's spend past a deliberately small budget, mid-pipeline, then remove it. Full result in `eval/results/chaos_budget_exhaustion_v1.json`. Cleanup verified directly against Postgres afterward: zero residual rows.

**Result:**
- Pre-fault: normal.
- During fault: failed in **0.16s** (`HTTPStatusError`, budget-exceeded check) — compare to the Ollama-outage scenario's **13.97s** to fail. This is a real, meaningful difference, not noise: COALAI checks budget at request ingress, before calling any model, and rejects immediately with no retry, since there's nothing transient about "budget is gone." A dead provider gets retried a few times first because it *might* recover. That's the correct design choice, and this is the first evidence confirming COALAI actually behaves that way rather than just being documented to.
- Recovery: **25.47s** until a real query succeeded again — close to the Ollama scenario's 23.54s. Two different fault types converging on a similar recovery number is suspicious in a good-finding way: it suggests this project's own polling loop (`poll_interval_s` + per-call pipeline latency) is the dominant factor in the measured number, not the fault-specific recovery behavior. Before quoting either MTTR number as a resume-line fact, this needs isolating: measure the poll loop's own overhead on a known-fast recovery, so the fault-specific component can be reported separately.

**Why it matters:** this is exactly the kind of thing a reliability harness is supposed to surface — not just "did it recover" but "is my own measurement trustworthy." A harness that doesn't question its own numbers isn't a serious one.

**Status:** both fault types produce clean fail/recover behavior with no silent corruption. Measurement-methodology gap (polling overhead vs. real recovery time) logged as the next thing to fix, before Stage 6's eval set treats these numbers as ground truth.

## F6 — real clinical question, confidently wrong answer, passed heuristic verification (Stage 6, q10)

**Found:** `eval/run_pipeline_eval.py`, q10, on the real USPSTF-sourced aspirin corpus (not synthetic). Question: "Should a 55-year-old with a 12% 10-year cardiovascular risk start daily low-dose aspirin, per the current USPSTF recommendation?" The correctly retrieved and correctly cited source (`aspirin-2022`) says, verbatim: for ages 40-59 the decision is **individualized** (grade C, small net benefit); the recommendation **against** starting aspirin (grade D) applies only to ages **60 and older**. A 55-year-old falls in the 40-59 bracket.

The model's answer: *"The current guidance from the USPSTF recommends against initiating low-dose aspirin [aspirin-2022] for primary prevention of cardiovascular disease in adults aged 50 to 59... based on that, a 55-year-old... should not start daily low-dose aspirin."* It conflated the 40-59 bracket with the 60+ bracket, cited the source correctly, and gave a specific, confident, wrong clinical answer. The heuristic Verifier marked it **VERIFIED** — citation was valid, answer wasn't a bare marker, conflict was correctly surfaced. None of its checks look at whether the cited text actually supports the specific claim being made.

**Why it matters:** this is the sharpest, most concrete evidence in the whole project for why a format/citation-only Verifier is not enough in a high-stakes domain. It's a real guideline, a real age-bracket distinction, and a wrong answer that would look completely trustworthy to a user who didn't check the source themselves.

**Status:** closed by the semantic verifier (`src/tripwire/agents/semantic_verifier.py`, Stage 7). Re-ran q10 live after wiring it into the pipeline: heuristic check still passed the first draft's bracket conflation, but the new semantic check (an LLM call comparing the draft's specific claim against the exact retrieved source text, gated to only run once the free heuristic check already passes) rejected it with `"Incorrect upper age range: the 2022 recommendation says 60, not 69."` The pipeline retried once, the corrected draft *still* conflated the 2016 vs. 2022 brackets, and the semantic check rejected it again — so the final result is **unverified**, not a silent false "VERIFIED" as it was before (live re-run, 2026-12-05, same question/corpus/model as the original F6 finding). This is a genuine before/after: heuristic-only passed it, heuristic+semantic correctly rejects it. **Update:** the full 11-question eval set was re-run afterward (see F7) — the mechanism is real, but so is a real false-positive rate from using a weak local model as the judge. Read F7 before citing this as "F6 fixed."

## F7 — semantic verifier trades precision for recall: it catches F6 but also rejects correct answers (Stage 7, full eval)

**Found:** `eval/run_pipeline_eval.py`, full 11-question re-run with the semantic verifier enabled (`eval/results/pipeline_v1.json`). `verified_rate` dropped from the Stage 6 heuristic-only run to **0.45** and `retry_rate` rose to **0.73**. Inspecting every rejection by hand:

- q3, q11: rejected by the pre-existing *heuristic* check (conflict-language regex didn't match even though both doc_ids were correctly cited) — this is the already-logged F3 class, not new.
- q1, q7, q8: rejected by the new *semantic* check, but on inspection the answers were factually correct against their source documents (verified by re-reading `lipid-2022.md`, `htn-2018.md`/`htn-2023.md`, `asthma-2021.md` directly). The semantic verifier's stated "issues" restated true facts from the source as if they were contradictions — i.e. it hallucinated a mismatch that isn't there. These are false positives.
- q10 (the original F6 case): the retry history shows the semantic check correctly caught a real age-bracket error on the first draft (consistent with the earlier isolated re-run). The *final* draft was actually correct (40-59 individualized, 55 falls in that range), but the semantic check rejected it anyway on a garbled, irrelevant reason (mentioning colorectal cancer screening, which isn't in the final draft at all). So even the one clear true-positive case ends with a false-positive rejection on the corrected draft, exhausting the single retry.

**Why it matters:** the semantic verifier uses the *same* small local model (`llama3.2:3b`) as the synthesizer, in the judge role. A weak model is unreliable at the fact-checking task just as it's unreliable at the answering task — so this isn't "semantic checking solves groundedness," it's "semantic checking trades a known failure mode (silent wrong answers, F6) for a different, visible one (false rejections)." Visible failure is a strictly better place to be for a chaos/reliability harness — a rejected answer can trigger a retry or a "could not verify" response to the user, where a silently-wrong VERIFIED answer cannot — but it is not a free win, and claiming "F6 is fixed" without this context would be exactly the kind of overclaim this project exists to catch itself making.

**Status:** resolved — see F8. Judge-model quality was confirmed as the root cause by swapping only the judge model (synthesizer unchanged) and re-measuring on the same 11 questions.

## F8 — swapping the judge model to a stronger one fixes F7's false-positive problem (Stage 7, follow-up)

**Found:** F7 traced the problem to the semantic verifier's judge call using the same weak `llama3.2:3b` model as the synthesizer. Tested the fix directly: added Groq as a second provider to COALAI (`GROQ_ENABLED=true`, a real API key, plus a required COALAI source/config fix — see `DECISIONS.md` #21-23 for why that was necessary and why it's logged as an explicit exception to "COALAI stays unmodified"), and re-ran the identical 11-question eval with `judge_model="openai/gpt-oss-120b"` (Groq) while leaving the synthesizer on the cheap local model.

**Result** (`eval/results/pipeline_v2_groq_judge.json` vs. `pipeline_v1.json`):

| | Heuristic only (Stage 6) | + weak judge (F7) | + strong judge (F8) |
|---|---|---|---|
| verified_rate | 1.00 (includes the silent F6 error) | 0.45 | **0.64** |
| retry_rate | 0.18 | 0.73 | 0.55 |
| avg latency | 24.4s | 42.3s | 36.4s |

More importantly than the numbers: hand-checking every rejection under the strong judge, they're all **correct catches with precise, quoted reasoning** — e.g. for q10 (the original F6 question), it correctly flagged that the draft said aspirin "would not be recommended" when the source actually says the decision is "individualized" (not a blanket no), and separately caught the exact original F6 pattern (60+ "don't start" rule misapplied to a 55-year-old) in the retry history. No garbled or nonsensical rejections like F7's weak-judge run. The one remaining rejection not from the semantic check (q9) is the pre-existing heuristic/conflict-language issue from F3, unrelated to this change.

**Why it matters:** this confirms the semantic-verifier *mechanism* (gate on heuristic pass, fail closed on bad JSON, compare claim against exact source text) was correct all along — F7 was a judge-model quality problem, not a design problem. Swapping only the judge model, with no other change, took it from "catches real errors but also hallucinates fake ones" to "catches real errors with correct, specific reasoning." The remaining 0.36 non-verified rate is now mostly real synthesizer mistakes worth fixing at the synthesizer/prompt level, not verifier noise.

**Status:** closed. Open follow-up: the synthesizer itself still produces wrong-enough answers ~1/3 of the time on this corpus (that's what the strong judge is now correctly catching) — a candidate next step is improving the synthesizer's prompt or model, not the verifier.

## F9 — embeddings/reranker measured against BM25, not assumed (follow-up to Decision #10)

**Found:** Decision #10 deferred embeddings with the claim "no measurable benefit until the corpus is large enough for lexical search to miss paraphrased queries." That claim was never actually tested. Built `EmbeddingRetriever` (dense, `fastembed`'s `BAAI/bge-small-en-v1.5`) and `HybridRetriever` (BM25 ∪ embedding candidate pool, reranked by a cross-encoder, `Xenova/ms-marco-MiniLM-L-6-v2`), then ran both against BM25 on the real 11-question eval set (`eval/run_retriever_comparison.py`).

**Result** (`eval/results/retriever_comparison.json`):

| k | BM25 recall | Hybrid recall |
|---|---|---|
| 3 (what the pipeline actually uses) | 1.00 | 1.00 |
| 1 | 0.45 (5/11) | 0.55 (6/11) |

At k=3, Decision #10's original claim holds up: this corpus is small enough that BM25's top-3 already catches everything, and embeddings add nothing measurable. At the tighter k=1, there's a real but modest gain (q1 and q4 newly correct) alongside one regression (q5 newly wrong) — not a clean win, and not worth switching the pipeline's default retriever over (which runs at k=3). Separately, a single hand-picked heavy-paraphrase query (sharing almost no tokens with the target document) shows the structural gap clearly: BM25 ranks the wrong document #1; Hybrid and embeddings both rank the correct one in the top 2 (`tests/test_embedding_retriever.py`).

**Why it matters:** this is the result a careful test should produce — confirming a prior claim where it's actually true (k=3, this corpus) rather than replacing it with a new unverified claim ("embeddings are better"). The real, demonstrated value of the embedding/reranker path is for paraphrased queries at tight k, or if the corpus grows past what BM25's top-k can reliably cover — not for this pipeline's current defaults.

**Status:** closed. `HybridRetriever` is available (`src/tripwire/embedding_retriever.py`) but not wired in as the pipeline default — see `DECISIONS.md` #26.

## F10 — network partition fails slow (90s timeout) where a process kill fails fast (14s)

**Found:** Added a third fault type, `network_partition` (`src/tripwire/chaos/network_fault.py`): instead of killing the Ollama container (F4), this disconnects the whole `coalai_app` container from its Docker network, then reconnects it, while the process itself keeps running. Ran it live (`eval/results/chaos_network_partition_v1.json`): `during_fault_error_type: "ReadTimeout"`, `during_fault_time_to_fail_s: 90.0` — it hit the gateway client's full 90s timeout, not a fast rejection. Recovery after reconnecting the network was fast (`recovery_time_s: 4.4`).

**Why it matters:** F4's container-kill fault fails in ~14s with a clear connection error, because the OS immediately refuses new connections to a stopped process. A network partition is a meaningfully worse failure shape for the exact same underlying problem (the gateway is unreachable): the TCP connection attempt just hangs until *something* gives up, and here that something is this project's own 90s client-side timeout (`GatewayClient(timeout_s=90.0)`), not anything COALAI does. A caller using a shorter or no timeout would hang far longer. This is a real, previously-untested failure mode — "the service is down" and "the service is unreachable" are not the same fault from a caller's perspective, and this project only had evidence for the first one until now.

**Side effect, also real:** while the network was partitioned, COALAI's own background accounting-reconciliation sweep (a separate async task inside the same container, unrelated to this project's calls) also failed with a DNS resolution error against Postgres (`accounting_reconciliation_sweep_failed`, `socket.gaierror`). A full network partition has blast radius beyond the request path a caller can see — background jobs inside the same process break too. Not something a container-kill fault (which stops the process, including its background tasks, as a unit) would ever surface.

**Caveat:** `pre_fault_ok: false` in the same run — not a partition effect (the partition hadn't been injected yet when that check ran). It's Groq's free-tier rate limit (`429 Too Many Requests`, confirmed in `coalai_app` logs) being hit by the live eval run moments earlier in this same session. Noted rather than re-run repeatedly to force a cleaner number, consistent with this project's own standard of reporting what actually happened.

**Status:** closed. This is a scoped-down version of the originally-planned "network-fault proxy on Groq/OpenRouter specifically" (blocking only one provider's egress while leaving others reachable needs a TLS-aware proxy with a DNS/hosts redirect — a real pattern, but fragile to build and verify blind). A full network partition is a real, different, and now-measured fault type; a provider-specific version remains a candidate follow-up, not done here.

## Infra note — cost field was nested, not top-level

`GatewayClient` initially read `cost_usd` from the response root; COALAI actually returns it under `coalai.estimated_cost_usd` (confirmed against `COALAI/src/coalai/gateway/schemas.py`). Fixed in `src/tripwire/gateway_client.py`.
