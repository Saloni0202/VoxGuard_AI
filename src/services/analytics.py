from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from ..models import Audit, Call, Violation


def overview(db: Session) -> dict:
    total = db.scalar(select(func.count(Call.id))) or 0
    by_call = dict(db.execute(select(Call.status, func.count()).group_by(Call.status)).all())
    by_audit = dict(db.execute(select(Audit.status, func.count()).group_by(Audit.status)).all())
    processed = by_call.get("COMPLETED", 0)
    crit = db.scalar(select(func.count(Audit.id)).where(Audit.status == "VIOLATION", Audit.max_severity == "CRITICAL")) or 0
    avg_ms = db.scalar(select(func.avg(Audit.processing_ms)))
    sev = dict(db.execute(select(Audit.max_severity, func.count()).where(Audit.status == "VIOLATION").group_by(Audit.max_severity)).all())
    safe = by_audit.get("SAFE", 0)
    return {"total_calls": total, "processed_calls": processed, "queued_calls": by_call.get("QUEUED", 0) + by_call.get("PROCESSING", 0),
            "failed_calls": by_call.get("FAILED", 0), "safe_calls": safe, "violations": by_audit.get("VIOLATION", 0),
            "critical_violations": crit, "review_required": by_audit.get("REVIEW_REQUIRED", 0),
            "undetermined": by_audit.get("UNDETERMINED", 0),
            "compliance_rate": round(safe / processed, 4) if processed else None,
            "avg_processing_ms": round(avg_ms, 2) if avg_ms is not None else None,
            "severity_distribution": {k: v for k, v in sev.items() if k}}


def violations(db: Session) -> dict:
    by_policy = db.execute(select(Violation.policy_id, Violation.confirmed, func.count()).group_by(Violation.policy_id, Violation.confirmed)).all()
    pol: dict = {}
    for pid, conf, n in by_policy:
        pol.setdefault(pid, {"policy_id": pid, "confirmed": 0, "needs_review": 0})["confirmed" if conf else "needs_review"] += n
    sev = dict(db.execute(select(Violation.severity, func.count()).where(Violation.confirmed.is_(True)).group_by(Violation.severity)).all())
    return {"by_policy": sorted(pol.values(), key=lambda x: x["policy_id"]), "by_severity": sev}


def trends(db: Session, days: int = 30) -> list[dict]:
    day = func.date(Audit.created_at)
    rows = db.execute(select(day, func.count(), func.sum(case((Audit.status == "VIOLATION", 1), else_=0)),
                             func.sum(case((Audit.status == "REVIEW_REQUIRED", 1), else_=0)))
                      .group_by(day).order_by(day.desc()).limit(days)).all()
    return [{"date": str(d), "audits": n, "violations": int(v or 0), "review_required": int(r or 0)} for d, n, v, r in reversed(rows)]


def agents(db: Session) -> list[dict]:
    rows = db.execute(select(Call.agent_id, func.count(Audit.id), func.sum(case((Audit.status == "VIOLATION", 1), else_=0)),
                             func.sum(case((Audit.status == "REVIEW_REQUIRED", 1), else_=0)), func.avg(Audit.risk_score))
                      .join(Audit, Audit.call_pk == Call.id).group_by(Call.agent_id).order_by(Call.agent_id)).all()
    return [{"agent_id": a, "audits": n, "violations": int(v or 0), "review_required": int(r or 0),
             "violation_rate": round((v or 0) / n, 4) if n else 0, "avg_risk_score": round(risk or 0, 1)} for a, n, v, r, risk in rows]
