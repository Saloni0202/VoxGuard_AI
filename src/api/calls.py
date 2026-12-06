from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import JSONResponse
from pydantic import ValidationError
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..config import settings
from ..database import get_db
from ..models import Audit, Call
from ..schemas import BatchIn, CallIn
from ..services.audit_service import ConflictError, audit_dict, call_dict, submit_call
from ..services.ingestion import IngestionError
from ..workers.queue import queue
from .deps import page_params

router = APIRouter(prefix="/api/v1/calls", tags=["calls"])


@router.post("", status_code=201)
def create_call(payload: CallIn, db: Session = Depends(get_db)):
    """Submit one call. Processed inline; duplicates return the existing record (HTTP 200)."""
    try:
        call, created = submit_call(db, payload)
    except IngestionError as e:
        raise HTTPException(422, str(e))
    except ConflictError as e:
        raise HTTPException(409, str(e))
    if created or call.status in ("QUEUED", "FAILED"):
        from ..services.audit_service import process_with_retry
        process_with_retry(call.call_id)
        db.refresh(call)
    body = {"duplicate": not created, **call_dict(call, with_transcript=False)}
    if call.audit:
        body["audit"] = audit_dict(call.audit, call)
    return JSONResponse(body, status_code=201 if created else 200)


@router.post("/batch", status_code=202)
def create_batch(batch: BatchIn, db: Session = Depends(get_db)):
    accepted, duplicates, rejected = [], [], []
    for i, raw in enumerate(batch.calls):
        try:
            payload = CallIn.model_validate(raw)
            call, created = submit_call(db, payload)
        except ValidationError as e:
            rejected.append({"index": i, "call_id": raw.get("call_id") if isinstance(raw, dict) else None,
                             "error": e.errors()[0]["msg"]}); continue
        except (IngestionError, ConflictError) as e:
            rejected.append({"index": i, "call_id": raw.get("call_id"), "error": str(e)}); continue
        if created or call.status in ("QUEUED", "FAILED"):
            accepted.append(call.call_id); queue.enqueue(call.call_id)
        else:
            duplicates.append(call.call_id)
    return {"accepted": accepted, "duplicates": duplicates, "rejected": rejected, "queue_mode": settings.queue_mode}


@router.get("")
def list_calls(status: str | None = None, audit_status: str | None = None, severity: str | None = None,
               agent_id: str | None = None, search: str | None = None, pp=Depends(page_params), db: Session = Depends(get_db)):
    page, size = pp
    q = select(Call).outerjoin(Audit, Audit.call_pk == Call.id)
    if status: q = q.where(Call.status == status)
    if audit_status: q = q.where(Audit.status == audit_status)
    if severity: q = q.where(Audit.max_severity == severity)
    if agent_id: q = q.where(Call.agent_id == agent_id)
    if search: q = q.where(or_(Call.call_id.ilike(f"%{search}%"), Call.agent_id.ilike(f"%{search}%")))
    total = db.scalar(select(func.count()).select_from(q.subquery()))
    rows = db.scalars(q.order_by(Call.id.desc()).offset((page - 1) * size).limit(size)).all()
    return {"total": total, "page": page, "page_size": size, "items": [call_dict(c, with_transcript=False) for c in rows]}


def _get(db, call_id):
    c = db.scalar(select(Call).where(Call.call_id == call_id))
    if not c:
        raise HTTPException(404, "call not found")
    return c


@router.get("/{call_id}")
def get_call(call_id: str, db: Session = Depends(get_db)):
    return call_dict(_get(db, call_id))


@router.get("/{call_id}/audit")
def get_call_audit(call_id: str, db: Session = Depends(get_db)):
    c = _get(db, call_id)
    if not c.audit:
        raise HTTPException(404, f"no completed audit yet (call status: {c.status})")
    return audit_dict(c.audit, c)
