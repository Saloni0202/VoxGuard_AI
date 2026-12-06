# Problem 4 – AI Voice Agent Safety & Invariant Verification

**Candidate Name:** Saloni Maijorwar
**Institution & Roll Identifier:** 23BAI10928
**GitHub Repository Link:** 
**Target Commit Hash:** 

## 1. Problem Definition
Autonomous voice agents handling ~100,000 calls/day (about 1.16/s average) can breach financial-compliance and safety policy. VoxGuard AI is an independent auditor: it ingests transcripts from external agents and decides whether each call violated policy. Policies used are illustrative project policies, not Yubi's.

## 2. Solution Approach with Use Case
A compliance analyst submits calls (single or batch). Each call is PII-masked, matched to policies by retrieval, checked by deterministic rules (agent turns only, negation-aware) and, optionally, an LLM. The result is one of SAFE, VIOLATION, REVIEW_REQUIRED, UNDETERMINED or FAILED, with evidence, severity, risk score and a downloadable report. Example: an agent saying "this is risk-free" is flagged FIN-001 CRITICAL; "I cannot guarantee returns" is SAFE.

## 3. User Interface Design
Streamlit light-theme dashboard with five pages: Overview, Call Audits (search, filters, flagged transcript), Violation Analytics, Policy Management (enable/disable, versions) and Audit Details. All figures come from the API; empty and error states are handled. Rendering was smoke-tested with Streamlit's AppTest harness, not with a human reviewer.

## 4. System Architecture & Technical Approach
FastAPI + SQLAlchemy (SQLite default, PostgreSQL in Compose). A LangGraph workflow has eight nodes: preprocess, PII detection, policy retrieval (own TF-IDF, offline), deterministic evaluation, optional LLM, decision, invariant verification and result. The LLM client is a plain OpenAI-compatible HTTP call with Pydantic-validated output; the system runs without any API key. Batch work runs on an in-process thread pool (a deliberate simplification of Redis/RQ).

## 5. Invariants, Concurrency & Edge Conditions
Invariants I1–I12 are pytest tests (`tests/test_invariants.py`) and I1, I2, I5, I6, I7 are also enforced at runtime. Unique constraints plus an atomic status claim prevent duplicate audits under concurrent submission/processing (tested with 16 and 8 threads). Audit and `COMPLETED` are committed together; failures become FAILED, never SAFE. LLM failure or a mandatory-LLM policy without an LLM yields REVIEW_REQUIRED. Empty or customer-only calls are UNDETERMINED; malformed input is rejected (422). Policy snapshots keep historical versions.

## 6. Empirical Benchmarks & Performance Metrics
Environment: 1 vCPU Linux sandbox, Python 3.12, SQLite, no LLM. Pipeline-only: ~150 calls/s, p50 ≈ 6 ms. End-to-end (submit + persist), sequential, 1,000 calls: ~100 calls/s, p50 9.3 ms, p95 14.0 ms, p99 17.0 ms. 8 threads: ~90 calls/s, p95 ≈ 205 ms. Real HTTP (uvicorn, 500 calls, 8 clients): 69.8 calls/s, p95 190 ms. Zero processing failures. Detection on the 37-case labelled set: precision/recall/F1 = 1.0 – but that set was authored with the rules (in-sample). A separate unseen 14-case probe gave recall 0.125, precision 1.0 (tiny sample). LLM-assisted quality, PostgreSQL and production capacity: NOT MEASURED.

## 7. Trade-Off Analysis & Scalability Limits
Rules are fast, explainable and offline but brittle on novel paraphrases; the LLM layer exists to close that gap but is unmeasured. SQLite writes are serialised, so scale-out needs PostgreSQL and a real queue (Redis/RQ). The thread pool is not durable across hard crashes. Average load (1.16/s) is far below local throughput, but peak load, real transcript length and LLM latency were not tested. Confidence values are uncalibrated.

## 8. AI Assistance Audit Log
Code, tests and documents were generated with Claude (Anthropic) and executed in its sandbox. Defects it introduced and that were caught: an audit-flush ordering bug, a sentence splitter breaking on "Mr.", negation-regex gaps, and inflated in-sample accuracy. Full record in `docs/ai_assistance_log.md`; the developer's own flawed-suggestion entry must be completed by the candidate.
