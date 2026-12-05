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

## Infra note — cost field was nested, not top-level

`GatewayClient` initially read `cost_usd` from the response root; COALAI actually returns it under `coalai.estimated_cost_usd` (confirmed against `COALAI/src/coalai/gateway/schemas.py`). Fixed in `src/tripwire/gateway_client.py`.
