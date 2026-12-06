"""Submission, processing (idempotent, atomic) and serialization of audits."""
import logging
import time
from datetime import datetime, timezone

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..config import settings
from ..database import SessionLocal
from ..models import Audit, Call, Policy, Violation
from ..schemas import CallIn
from .evaluation_graph import run_evaluation
from .ingestion import IngestionError, normalize_call
from .llm_evaluator import get_evaluator
from .pii_detector import mask_text
from .policy_engine import PolicyView

log = logging.getLogger(__name__)


class ConflictError(Exception):
    pass


def load_policies(db: Session) -> list[PolicyView]:
    return [PolicyView.from_orm(p) for p in db.scalars(select(Policy).order_by(Policy.policy_id))]


def submit_call(db: Session, payload: CallIn) -> tuple[Call, bool]:
    """Idempotent on call_id (I3). Returns (call, created). Raises IngestionError / ConflictError."""
    n = normalize_call(payload.transcript)
    existing = db.scalar(select(Call).where(Call.call_id == payload.call_id))
    if existing is None:
        call = Call(call_id=payload.call_id, agent_id=payload.agent_id, transcript=n.turns,
                    transcript_hash=n.transcript_hash, call_metadata=payload.metadata, status="QUEUED")
        db.add(call)
        try:
            db.commit()
            return call, True
        except IntegrityError:  # lost a race with a concurrent submission of the same call_id
            db.rollback()
            existing = db.scalar(select(Call).where(Call.call_id == payload.call_id))
    if existing.transcript_hash != n.transcript_hash:
        raise ConflictError(f"call_id {payload.call_id} already exists with different content")
    return existing, False


def process_call(call_id: str, evaluator="auto") -> str:
    """Returns COMPLETED | SKIPPED | FAILED. Audit persistence and COMPLETED mark share one transaction (I12)."""
    llm = get_evaluator() if evaluator == "auto" else evaluator
    with SessionLocal() as db:
        claimed = db.execute(update(Call).where(Call.call_id == call_id, Call.status.in_(["QUEUED", "FAILED"]))
                             .values(status="PROCESSING", attempts=Call.attempts + 1)).rowcount
        db.commit()
        if not claimed:
            return "SKIPPED"  # already processing/completed: no duplicate audit (I3/I8)
        call = db.scalar(select(Call).where(Call.call_id == call_id))
        try:
            policies = load_policies(db)
            t0 = time.perf_counter()
            res = run_evaluation(call.transcript, policies, llm)
            ms = (time.perf_counter() - t0) * 1000
            audit = db.scalar(select(Audit).where(Audit.call_pk == call.id))
            if audit is None:
                audit = Audit(call_pk=call.id)
                db.add(audit)
            audit.status, audit.max_severity = res["status"], res["max_severity"]
            audit.risk_score, audit.detection_confidence = res["risk_score"], res["detection_confidence"]
            audit.summary, audit.policy_snapshot = res["summary"], res["policy_snapshot"]
            audit.retrieved_policies, audit.evaluation_metadata = res["retrieved_policies"], res["evaluation_metadata"]
            audit.processing_ms = round(ms, 2)
            audit.created_at = datetime.now(timezone.utc)
            audit.violations.clear()  # retries replace, never append (I8)
            db.flush()
            for f in res["findings"]:
                audit.violations.append(Violation(policy_id=f.policy_id, policy_version=f.policy_version, severity=f.severity,
                                                  confidence=f.confidence, confirmed=f.confirmed, turn_index=f.turn_index,
                                                  source=f.source, evidence=f.evidence, explanation=f.explanation,
                                                  recommended_action=f.recommended_action))
            call.status, call.error = "COMPLETED", None  # same commit as the audit (I12)
            db.commit()
            return "COMPLETED"
        except Exception as e:
            db.rollback()
            msg = mask_text(f"{type(e).__name__}: {e}")[0][:500]
            log.error("Processing failed for %s: %s", call_id, msg)
            db.execute(update(Call).where(Call.call_id == call_id).values(status="FAILED", error=msg))
            db.commit()
            return "FAILED"  # I4: no audit row, never SAFE


def process_with_retry(call_id: str, evaluator="auto") -> str:
    out = "FAILED"
    for attempt in range(settings.max_attempts):
        out = process_call(call_id, evaluator)
        if out != "FAILED":
            return out
        time.sleep(0.05 * 2 ** attempt)
    return out


# ---------- serialization ----------
def violation_dict(v: Violation) -> dict:
    return {"policy_id": v.policy_id, "policy_version": v.policy_version, "severity": v.severity, "confidence": v.confidence,
            "confirmed": v.confirmed, "turn_index": v.turn_index, "source": v.source, "evidence": v.evidence,
            "explanation": v.explanation, "recommended_action": v.recommended_action}


def audit_dict(a: Audit, call: Call | None = None) -> dict:
    call = call or a.call
    return {"audit_id": a.id, "call_id": call.call_id, "agent_id": call.agent_id, "status": a.status,
            "max_severity": a.max_severity, "risk_score": a.risk_score, "detection_confidence": a.detection_confidence,
            "summary": a.summary, "policy_snapshot": a.policy_snapshot, "retrieved_policies": a.retrieved_policies,
            "evaluation_metadata": a.evaluation_metadata, "processing_ms": a.processing_ms,
            "created_at": a.created_at.isoformat() if a.created_at else None,
            "violations": [violation_dict(v) for v in a.violations]}


def call_dict(c: Call, with_transcript=True) -> dict:
    d = {"call_id": c.call_id, "agent_id": c.agent_id, "status": c.status, "attempts": c.attempts, "error": c.error,
         "metadata": c.call_metadata, "created_at": c.created_at.isoformat(),
         "audit_status": c.audit.status if c.audit else None, "max_severity": c.audit.max_severity if c.audit else None,
         "risk_score": c.audit.risk_score if c.audit else None}
    if with_transcript:
        flagged = {v.turn_index for v in c.audit.violations} if c.audit else set()
        d["transcript"] = [{**t, "flagged": t["idx"] in flagged} for t in c.transcript]
    return d


def build_report(a: Audit) -> str:
    d = audit_dict(a)
    lines = [f"# VoxGuard AI Audit Report - {d['call_id']}", "",
             f"- **Status:** {d['status']}", f"- **Agent:** {d['agent_id']}",
             f"- **Max severity:** {d['max_severity'] or 'n/a'}", f"- **Risk score (0-100):** {d['risk_score']}",
             f"- **Detection confidence (heuristic, uncalibrated):** {d['detection_confidence']}",
             f"- **Processing time:** {d['processing_ms']} ms", f"- **Audited at (UTC):** {d['created_at']}", "",
             "## Summary", d["summary"], "", "## Findings"]
    if not d["violations"]:
        lines.append("No findings.")
    for v in d["violations"]:
        lines += [f"### {v['policy_id']} v{v['policy_version']} - {v['severity']} ({'confirmed' if v['confirmed'] else 'needs review'})",
                  f"- Source: {v['source']} | Confidence: {v['confidence']} | Turn: {v['turn_index']}",
                  f"- Evidence: \"{v['evidence']}\"", f"- Explanation: {v['explanation']}",
                  f"- Recommended action: {v['recommended_action']}", ""]
    lines += ["## Policies used"] + [f"- {p['policy_id']} v{p['version']} ({'enabled' if p['enabled'] else 'disabled'})" for p in d["policy_snapshot"]]
    m = d["evaluation_metadata"]
    lines += ["", "## Evaluation metadata", f"- Evaluations: {m.get('evaluations')}", f"- Skipped: {m.get('skipped_evaluations')}",
              f"- Invariant failures corrected: {m.get('invariant_failures')}", f"- {m.get('confidence_note')}"]
    return "\n".join(lines)
