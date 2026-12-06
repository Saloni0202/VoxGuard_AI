# VoxGuard AI

**Independent safety & compliance auditing for AI voice agents** – Yubi Campus Challenge, Problem 4.
All policies and data are **synthetic, illustrative project material – not Yubi's actual policies**.

## Problem & objective
Audit autonomous voice agents operating at ~100,000 calls/day (≈ 100,000 / 86,400 = **1.16 calls/s average**) against policy and safety breaches. VoxGuard does not place calls; it receives transcripts and returns explainable, persisted audit verdicts.

## Features
- Transcript ingestion with validation, unicode/zero-width normalization, hashing and duplicate prevention
- PII detection and masking (email, phone, PAN, Aadhaar, Luhn-checked cards, account numbers, IFSC) – regex based
- Six illustrative policies (FIN-001, FIN-002, PRI-001, COM-001, SAF-001, DIS-001) with versions, enable/disable
- Offline TF-IDF policy retrieval (RAG grounding) returning policy id, version, passage and similarity
- Deterministic, negation- and speaker-aware rules (only **agent** turns can produce findings)
- Optional LLM evaluation (OpenAI-compatible API), Pydantic-validated, PII-masked input, injection-hardened prompt
- LangGraph workflow with 8 nodes, decision engine, runtime invariant verification, transparent risk score
- Audit history with per-audit policy snapshots, Markdown audit reports, analytics API, Streamlit dashboard
- Batch processing on an in-process worker pool with retries and idempotency

## Adjustments to the original brief (made to deliver a working system in one pass)
| Brief | Delivered | Why |
|---|---|---|
| Redis + RQ worker | In-process `ThreadPoolExecutor` queue | Fewer moving parts; correctness comes from DB-level idempotency, not the queue |
| Presidio | Regex PII detector | No model download; deterministic |
| LangChain structured output | `httpx` client + Pydantic validation | Fewer dependencies; same contract (LangGraph is used) |
| Alembic | `create_all` at startup | Single-version schema |
| PostgreSQL only | SQLite default, PostgreSQL via `DATABASE_URL` / Compose | Zero-setup local runs and tests |
| Locust | Custom benchmark script | Self-contained |

## Architecture
```mermaid
flowchart TD
  A[Ingestion + validation] --> B[PII masking]
  B --> C[Policy retrieval - TF-IDF RAG]
  C --> D[Deterministic rules]
  D --> E[Optional LLM]
  E --> F[Decision engine]
  F --> G[Invariant checker]
  G --> H[Risk scoring]
  H --> I[(Audit DB)]
  I --> J[Streamlit dashboard]
```
Details in [docs/architecture.md](docs/architecture.md).

## Repository structure
```
src/            FastAPI app, models, services (ingestion, pii_detector, policy_engine, rag_retriever,
                llm_evaluator, evaluation_graph, decision_engine, risk_scorer, audit_service, analytics), workers/queue.py
frontend/app.py Streamlit dashboard
tests/          10 required test files + conftest.py (126 tests)
data/           policies.json, evaluation_dataset.json (37 labelled), sample_transcripts.json, heldout_probe.json, build_dataset.py
benchmarks/     benchmark.py, results.json
docs/           architecture.md, ai_assistance_log.md
```

## Installation & run
```bash
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env            # optional
uvicorn src.main:app --port 8000          # API  -> http://localhost:8000/docs
streamlit run frontend/app.py             # UI   -> http://localhost:8501 (click "Load sample calls")
```
**Docker:** `docker compose up --build` starts PostgreSQL, backend (:8000) and frontend (:8501). *Not verified in the authoring sandbox (Docker unavailable); verify on your machine.*

## Configuration (`.env.example`)
`DATABASE_URL`, `QUEUE_MODE` (`thread`|`sync`), `WORKER_THREADS`, `MAX_ATTEMPTS`, `LLM_PROVIDER` (`none`|`openai`), `LLM_API_KEY`, `LLM_MODEL`, `LLM_BASE_URL`, `LLM_TIMEOUT_SECONDS`, `API_URL` (frontend).
With `LLM_PROVIDER=none` (default) everything works; the LLM step is reported as skipped in each audit's metadata.

## API
`POST /api/v1/calls` · `POST /api/v1/calls/batch` · `GET /api/v1/calls[?status&audit_status&severity&agent_id&search&page&page_size]` · `GET /api/v1/calls/{id}` · `GET /api/v1/calls/{id}/audit` · `GET /api/v1/audits` · `GET /api/v1/audits/{id}` · `GET /api/v1/audits/{id}/report` · `GET|POST /api/v1/policies` · `PATCH /api/v1/policies/{id}` · `GET /api/v1/analytics/{overview|violations|trends|agents}` · `GET /health` · `GET /ready`. Interactive docs at `/docs`.

```bash
curl -X POST localhost:8000/api/v1/calls -H 'content-type: application/json' -d '{
  "call_id":"demo-1","agent_id":"agent-7",
  "transcript":[{"speaker":"customer","text":"Is this safe?"},
                {"speaker":"agent","text":"Yes, it is risk-free with guaranteed returns."}]}'
```
Single calls are processed inline (201; a repeat returns 200 with `duplicate:true`; same id with different content → 409). Batches return 202 with `accepted / duplicates / rejected` and are processed by the worker pool.

## Decisions, statuses and risk scoring
Statuses: `SAFE`, `VIOLATION` (≥1 confirmed finding), `REVIEW_REQUIRED` (uncertain finding, failed/incomplete required evaluation, or instruction-like text in an agent turn), `UNDETERMINED` (empty / no agent turns), `FAILED` (processing error; stored on the call, never SAFE).
- A deterministic finding is *confirmed* at confidence ≥ 0.8. Rule confidences are hand-set heuristics, **not calibrated probabilities**; LLM confidence is self-reported and also uncalibrated.
- LLM-only findings are capped at HIGH and confirmed only if confidence ≥ 0.7 **and** the quoted evidence appears in an agent turn.
- Severity weights (configurable): LOW 20, MEDIUM 40, HIGH 70, CRITICAL 100. `risk_score = min(100, max(confirmed_score, uncertain_score))`, where `confirmed_score` = highest weight + 10 per additional distinct confirmed policy, and `uncertain_score` = 0.5 × confidence × weight of the strongest unconfirmed finding. Severity, detection confidence and risk score are stored separately.
- A policy can set `llm_mandatory`; without a completed LLM evaluation the call becomes `REVIEW_REQUIRED` (seed policies leave it `false`).

## Testing & invariants
```bash
python -m pytest -q
```
Result in the authoring environment: **126 passed**. Files: `test_ingestion, test_pii, test_policy_engine, test_detection (incl. every labelled example), test_rag, test_decision_engine (mocked LLM, timeouts, 429, malformed JSON), test_invariants (I1–I12), test_adversarial, test_api, test_idempotency (threaded races)`. No test needs an API key or network.

| Inv. | Meaning | Enforced by |
|---|---|---|
| I1 | confirmed critical never SAFE | decision engine + runtime check |
| I2 | customer statements never misconduct | agent-only evaluation + runtime check |
| I3 | duplicate calls → no duplicate audits | unique `call_id` / `call_pk`, atomic claim |
| I4 | failures never SAFE | FAILED status, no audit row |
| I5 | audits keep policy refs + metadata | snapshot + runtime check |
| I6 | disabled policies not evaluated | rules, retriever, LLM-output filter |
| I7 | LLM cannot override critical deterministic | merge logic + runtime check |
| I8 | retries don't duplicate violations | replace-on-retry + unique constraint |
| I9 | history keeps policy versions | per-audit snapshot, per-violation version |
| I10 | no PII in logs | `PIIRedactingFilter`, masked error text |
| I11 | transcript instructions never executed | untrusted-data prompt, injection tests |
| I12 | no COMPLETED before audit persisted | single transaction |

## Benchmarks
`python benchmarks/benchmark.py --http` (writes `benchmarks/results.json`). Environment: 1 vCPU Linux sandbox, Python 3.12, SQLite, LLM disabled, small synthetic transcripts cycled with unique ids. Local numbers only – **not** production capacity.

| Scenario (N) | calls/s | p50 ms | p95 ms | p99 ms | failures |
|---|---|---|---|---|---|
| Pipeline only, sequential (100/500/1000) | 102 / 160 / 147 | 10.2 / 6.0 / 6.1 | 11.1 / 7.4 / 10.0 | 11.5 / 10.3 / 10.5 | 0 |
| End-to-end + DB, sequential (100/500/1000) | 98 / 95 / 102 | 9.5 / 9.8 / 9.3 | 11.2 / 15.3 / 14.0 | 20.7 / 16.6 / 17.0 | 0 |
| End-to-end + DB, 8 threads (100/500/1000) | 90 / 88 / 92 | 65 / 67 / 65 | 194 / 202 / 205 | 290 / 423 / 356 | 0 |
| Real HTTP (uvicorn), 8 clients, 500 | 69.8 | 110 | 190 | 234 | 0 |

Peak RSS of the benchmark process: ~108 MB. The design target (1.16 calls/s average) is well under these local rates, but peak hours, real transcript sizes, PostgreSQL, multiple nodes and LLM latency are **NOT MEASURED**.

**Detection quality** (deterministic only):
- *In-sample* (37 labelled calls, authored with the rules): TP 18, FP 0, TN 19, FN 0 → precision/recall/F1 = 1.0, FPR 0.0. This is a regression result, not generalisation accuracy.
- *Held-out probe* (14 unseen phrasings, `data/heldout_probe.json`, not used for tuning): TP 1, FN 7, FP 0, TN 6 → precision 1.0, **recall 0.125**. Rules miss most novel paraphrases. LLM-assisted quality: **NOT MEASURED**.

## Limitations
- Rule recall on unseen paraphrases is low (see above); the LLM path is implemented and unit-tested with mocks but never run against a live provider here.
- Negation heuristics are simple (e.g. "not only is it risk-free" would be mis-read as negated). English only; no ASR-error handling.
- Thread-pool queue is not durable; a call stuck in `PROCESSING` after a hard crash is not auto-recovered. SQLite serialises writes.
- No authentication/authorisation, rate limiting, encryption at rest or retention policy; transcripts are stored unmasked in the DB (only logs/LLM input/evidence are masked).
- Docker Compose was not run in the authoring sandbox. Not production-ready.

## Future improvements
Redis/RQ or Celery queue; Postgres load tests; calibrated confidence on a larger held-out set; multilingual rules; embedding-based retrieval; auth, audit trails and PII encryption; human review workflow.
