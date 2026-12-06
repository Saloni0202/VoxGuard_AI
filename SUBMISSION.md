## AI Voice Agent Safety & Invariant Verification

**Candidate Name:** Saloni Maijorwar

**Institution & Roll Identifier:** 23BAI10928

**Selected Problem:** Problem 4 – AI Voice Agent Safety & Invariant Verification

**GitHub Repository:** [https://github.com/Saloni0202/VoxGuard_AI](https://github.com/Saloni0202/VoxGuard_AI)

**Frozen Commit SHA:** 3bf4f29e36bc996045cce9d019370a9b81fe6f85

### 1. Problem Definition

Autonomous voice agents handling approximately 100,000 calls per day can produce responses that violate financial, privacy and safety policies. VoxGuard AI addresses this challenge through an independent auditing system that evaluates conversation transcripts and identifies potential policy violations. It processes transcripts from external voice agents rather than placing calls itself. All policies and evaluation data are illustrative and are not Yubi's internal policies.

### 2. Solution Approach with Use Case

VoxGuard AI allows compliance analysts to submit individual calls or batches of transcripts for automated auditing. Each transcript undergoes validation, PII masking, policy retrieval, deterministic rule evaluation and optional LLM-based evaluation.

The system identifies violations with supporting evidence, policy references, severity and confidence information. Each audit receives one of five statuses: `SAFE`, `VIOLATION`, `REVIEW_REQUIRED`, `UNDETERMINED` or `FAILED`.

For example, an agent claiming that an investment is risk-free can trigger a financial compliance finding, whereas an agent explicitly refusing to guarantee returns should not be flagged.

### 3. User Interface Design

The application provides a Streamlit dashboard with five sections: Overview, Call Audits, Violation Analytics, Policy Management and Audit Details. It supports call search, filtering, transcript inspection, policy version management and audit report generation. Dashboard information is retrieved from the backend API. UI rendering was smoke-tested using Streamlit's AppTest harness.

### 4. System Architecture & Technical Approach

The backend uses FastAPI and SQLAlchemy, with SQLite as the default database and PostgreSQL support through Docker Compose. A LangGraph workflow coordinates eight stages: preprocessing, PII detection, policy retrieval, deterministic evaluation, optional LLM evaluation, decision making, invariant verification and result persistence.

Policy retrieval uses an offline TF-IDF-based approach. Deterministic detection considers speaker roles and negation. The optional LLM integration uses an OpenAI-compatible API with Pydantic-validated responses. The application can operate without an external LLM API key.

### 5. Invariants, Concurrency & Edge Conditions

The system implements 12 invariants covering critical violations, speaker attribution, duplicate submissions, failed processing, policy version history, PII logging, prompt injection and audit persistence.

Database uniqueness constraints and atomic status updates help prevent duplicate audits during concurrent submissions. Tests include concurrent execution with 16 and 8 threads. Audit persistence and completion status are committed together so that failed processing is never silently marked as safe.

### 6. Empirical Benchmarks & Performance Metrics

Benchmarks were conducted in a 1-vCPU Linux environment using Python 3.12 and SQLite, with the LLM disabled.

- Pipeline-only throughput: approximately 150 calls/second.
- Sequential end-to-end processing: approximately 100 calls/second for 1,000 calls, with p95 latency of 14 ms.
- Eight-thread processing: approximately 90 calls/second, with p95 latency of 205 ms.
- HTTP benchmark: 69.8 calls/second across 500 requests, with p95 latency of 190 ms.
- Processing failures in these benchmark runs: zero.

On the 37-case labelled dataset, precision, recall and F1 were 1.0. However, this dataset was authored alongside the rules. On a separate 14-case unseen probe, recall was 0.125 and precision was 1.0. These results indicate that novel paraphrases remain a significant detection challenge. LLM-assisted accuracy and production-scale performance were not measured.

### 7. Trade-Off Analysis & Scalability Limits

Deterministic rules provide fast, explainable and offline evaluation but can miss unfamiliar expressions. The optional LLM layer offers additional contextual evaluation but requires further empirical validation.

The current in-process thread pool is simpler to operate but is not durable across hard crashes. SQLite also limits concurrent write scalability. Larger deployments would require a durable queue such as Redis/RQ, PostgreSQL, calibrated detection confidence and testing under realistic peak workloads.

### 8. AI Assistance Audit Log

AI assistance was used during code, test and documentation development. The assistance and observed defects are documented in `docs/ai_assistance_log.md`. Reported issues include audit-flush ordering, sentence splitting, negation handling and overestimated in-sample accuracy. The final implementation and test results should be reviewed and verified by the candidate before submission.
