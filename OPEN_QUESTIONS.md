# Open questions

| # | Question | Why it matters | Blocking? |
|---|---|---|---|
| 1 | Exact clinical guideline corpus source (e.g. NICE, WHO, specific specialty society guidelines) and whether it includes genuinely superseded/conflicting versions | Conflict-detection eval is meaningless without at least a few real version/contradiction pairs in the corpus | Yes — needed before Stage 1 |
| 2 | How much total time is available for Tripwire specifically, given it is one of four parallel resume projects | Determines whether all 3 fault injectors + full eval suite are in scope, or whether Stage 5/6 get cut to a smaller version | No — can proceed on Stage 1, needed before Stage 4 |
| 3 | Confirm local inference budget: Ollama model size that fits in 6GB VRAM alongside embedding model running at the same time | Affects which local model is used for agent LLM calls and whether retrieval runs on CPU or GPU | No — resolved during Stage 1 setup |
