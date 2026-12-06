from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..database import get_db
from ..services import analytics

router = APIRouter(prefix="/api/v1/analytics", tags=["analytics"])


@router.get("/overview")
def overview(db: Session = Depends(get_db)): return analytics.overview(db)


@router.get("/violations")
def violations(db: Session = Depends(get_db)): return analytics.violations(db)


@router.get("/trends")
def trends(days: int = 30, db: Session = Depends(get_db)): return analytics.trends(db, min(max(days, 1), 365))


@router.get("/agents")
def agents(db: Session = Depends(get_db)): return analytics.agents(db)
