from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Policy
from ..schemas import PolicyIn, PolicyOut, PolicyPatch

router = APIRouter(prefix="/api/v1/policies", tags=["policies"])


def bump(version: str) -> str:
    major, _, minor = version.partition(".")
    return f"{major}.{int(minor or 0) + 1}"


@router.get("", response_model=list[PolicyOut])
def list_policies(db: Session = Depends(get_db)):
    return db.scalars(select(Policy).order_by(Policy.policy_id)).all()


@router.post("", response_model=PolicyOut, status_code=201)
def create_policy(p: PolicyIn, db: Session = Depends(get_db)):
    if db.get(Policy, p.policy_id):
        raise HTTPException(409, "policy already exists")
    row = Policy(**p.model_dump(), version="1.0")
    db.add(row); db.commit()
    return row


@router.patch("/{policy_id}", response_model=PolicyOut)
def patch_policy(policy_id: str, patch: PolicyPatch, db: Session = Depends(get_db)):
    """Any change bumps the version. Past audits keep the version snapshot they used (I9)."""
    row = db.get(Policy, policy_id)
    if not row:
        raise HTTPException(404, "policy not found")
    changes = {k: v for k, v in patch.model_dump(exclude_unset=True).items() if v is not None and getattr(row, k) != v}
    if changes:
        for k, v in changes.items():
            setattr(row, k, v)
        row.version = bump(row.version)
        row.updated_at = datetime.now(timezone.utc)
        db.commit()
    return row
