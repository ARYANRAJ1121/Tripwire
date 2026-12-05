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

## Infra note — cost field was nested, not top-level

`GatewayClient` initially read `cost_usd` from the response root; COALAI actually returns it under `coalai.estimated_cost_usd` (confirmed against `COALAI/src/coalai/gateway/schemas.py`). Fixed in `src/tripwire/gateway_client.py`.
