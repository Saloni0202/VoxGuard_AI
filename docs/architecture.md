# Architecture

```mermaid
flowchart TD
  A[POST /calls or /calls/batch] --> B[Ingestion: validate + normalize + hash]
  B -->|duplicate call_id| X[Return existing record]
  B --> Q[(calls table: QUEUED)]
  Q --> W[Thread-pool worker: atomic claim QUEUED/FAILED -> PROCESSING]
  W --> G
  subgraph G[LangGraph evaluation workflow]
    N1[preprocess_node] --> N2[pii_detection_node] --> N3[policy_retrieval_node] --> N4[deterministic_evaluation_node]
    N4 --> N5[llm_evaluation_node optional] --> N6[decision_node] --> N7[invariant_verification_node] --> N8[audit_result_node]
  end
  G --> P[(Single transaction: audit + violations + call=COMPLETED)]
  G -.exception.-> F[call=FAILED, never SAFE]
  P --> API[Analytics API] --> UI[Streamlit dashboard]
```

Key design choices
- **One transaction** persists the audit, violations and the `COMPLETED` mark (I12). Any exception leaves the call `FAILED` with no audit row (I4).
- **Idempotency**: unique `calls.call_id`, unique `audits.call_pk`, unique `(audit_id, policy_id, turn_index, source)` on violations, and an atomic `UPDATE ... WHERE status IN (QUEUED, FAILED)` claim so concurrent workers cannot double-process (I3, I8).
- **Policy history**: each audit stores a snapshot of all policies and versions (I9); each violation stores its policy version.
- **LLM isolation**: only PII-masked text leaves the process; the transcript sits inside `<transcript>` tags marked untrusted; output is Pydantic-validated; LLM-only findings are capped at HIGH, need confidence >= 0.7 and evidence found in agent turns to be confirmed; they can never remove a deterministic finding.
- **Queue**: in-process thread pool (adjustment from Redis/RQ). Restart recovery re-enqueues `QUEUED` calls. A call stuck in `PROCESSING` after a hard crash is NOT auto-recovered.
