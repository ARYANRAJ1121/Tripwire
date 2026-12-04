# Decisions log

| # | Decision | Reason | Status |
|---|---|---|---|
| 1 | Project name: Tripwire | Catchy, reads as a real infra/security tool, carries the "catches failure as it happens" concept without needing "AI" in the name | Final |
| 2 | Core deliverable is the chaos-testing harness, not the RAG app | A 5-agent RAG demo alone is now a generic/tutorial-level project; a harness that validates agent-pipeline reliability against a real gateway is a rarer, more senior artifact | Final |
| 3 | RAG pipeline (planner/retriever/conflict-check/synthesizer/verifier) is the realistic *test workload*, not the product | Its job is to generate realistic multi-call agentic traffic for the harness to break, and to give the harness something non-trivial to check (groundedness, conflict surfacing) when things go wrong | Final |
| 4 | Domain: clinical guidelines | Highest-stakes domain among the options considered (financial filings, legal contracts, Indian tax/compliance); "silently wrong" is the worst failure mode, which makes it the sharpest demo for a reliability tool | Final |
| 5 | System under test: existing COALAI gateway, used unmodified via its API | Reuses already-built routing/fallback/budget/circuit-breaker infra instead of rebuilding it; keeps this project's scope to the harness + workload, not gateway internals | Final |
| 6 | No LangChain/LlamaIndex for the agent pipeline | Custom, traceable agent classes are easier to instrument and fault-inject precisely; a framework would obscure exactly where a fault hits | Final |
| 7 | Repo is private on GitHub (ARYANRAJ1121/Tripwire) | User's explicit instruction | Final |
| 8 | Metrics store: SQLite | Simplest option sufficient for single-user, local-scale trace/result storage; avoids Postgres setup overhead for no real benefit at this scale | Final |
