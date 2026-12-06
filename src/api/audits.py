from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import PlainTextResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Audit, Call, Violation
from ..services.audit_service import audit_dict, build_report
from .deps import page_params

router = APIRouter(prefix="/api/v1/audits", tags=["audits"])


@router.get("")
def list_audits(status: str | None = None, severity: str | None = None, policy_id: str | None = None,
                pp=Depends(page_params), db: Session = Depends(get_db)):
    page, size = pp
    q = select(Audit).join(Call, Call.id == Audit.call_pk)
    if status: q = q.where(Audit.status == status)
    if severity: q = q.where(Audit.max_severity == severity)
    if policy_id: q = q.where(Audit.id.in_(select(Violation.audit_id).where(Violation.policy_id == policy_id)))
    total = db.scalar(select(func.count()).select_from(q.subquery()))
    rows = db.scalars(q.order_by(Audit.id.desc()).offset((page - 1) * size).limit(size)).all()
    return {"total": total, "page": page, "page_size": size, "items": [audit_dict(a) for a in rows]}


def _get(db, audit_id):
    a = db.get(Audit, audit_id)
    if not a:
        raise HTTPException(404, "audit not found")
    return a


@router.get("/{audit_id}")
def get_audit(audit_id: int, db: Session = Depends(get_db)):
    return audit_dict(_get(db, audit_id))


@router.get("/{audit_id}/report", response_class=PlainTextResponse)
def get_report(audit_id: int, db: Session = Depends(get_db)):
    return PlainTextResponse(build_report(_get(db, audit_id)), media_type="text/markdown")
