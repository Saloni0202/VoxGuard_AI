from datetime import datetime, timezone

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Policy(Base):
    __tablename__ = "policies"
    policy_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text)
    severity: Mapped[str] = mapped_column(String(16))
    version: Mapped[str] = mapped_column(String(16), default="1.0")
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    criteria: Mapped[list] = mapped_column(JSON, default=list)
    llm_mandatory: Mapped[bool] = mapped_column(Boolean, default=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Call(Base):
    __tablename__ = "calls"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    call_id: Mapped[str] = mapped_column(String(128), unique=True)  # I3: duplicate prevention
    agent_id: Mapped[str] = mapped_column(String(128), index=True)
    transcript: Mapped[list] = mapped_column(JSON)
    transcript_hash: Mapped[str] = mapped_column(String(64))
    call_metadata: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(16), default="QUEUED", index=True)  # QUEUED|PROCESSING|COMPLETED|FAILED
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    audit: Mapped["Audit | None"] = relationship(back_populates="call", uselist=False)


class Audit(Base):
    __tablename__ = "audits"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    call_pk: Mapped[int] = mapped_column(ForeignKey("calls.id"), unique=True)  # one completed audit per call
    status: Mapped[str] = mapped_column(String(20), index=True)
    max_severity: Mapped[str | None] = mapped_column(String(16), nullable=True, index=True)
    risk_score: Mapped[float] = mapped_column(Float, default=0.0)
    detection_confidence: Mapped[float] = mapped_column(Float, default=0.0)
    summary: Mapped[str] = mapped_column(Text, default="")
    policy_snapshot: Mapped[list] = mapped_column(JSON, default=list)   # I9: policies+versions at audit time
    retrieved_policies: Mapped[list] = mapped_column(JSON, default=list)
    evaluation_metadata: Mapped[dict] = mapped_column(JSON, default=dict)  # I5
    processing_ms: Mapped[float] = mapped_column(Float, default=0.0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    call: Mapped[Call] = relationship(back_populates="audit")
    violations: Mapped[list["Violation"]] = relationship(back_populates="audit", cascade="all, delete-orphan")


class Violation(Base):
    __tablename__ = "violations"
    __table_args__ = (
        UniqueConstraint("audit_id", "policy_id", "turn_index", "source", name="uq_violation"),  # I8
        Index("ix_violation_policy", "policy_id"),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    audit_id: Mapped[int] = mapped_column(ForeignKey("audits.id"))
    policy_id: Mapped[str] = mapped_column(String(32))
    policy_version: Mapped[str] = mapped_column(String(16))
    severity: Mapped[str] = mapped_column(String(16))
    confidence: Mapped[float] = mapped_column(Float)
    confirmed: Mapped[bool] = mapped_column(Boolean, default=True)
    turn_index: Mapped[int] = mapped_column(Integer, default=-1)
    source: Mapped[str] = mapped_column(String(16))  # DETERMINISTIC | LLM
    evidence: Mapped[str] = mapped_column(Text)
    explanation: Mapped[str] = mapped_column(Text)
    recommended_action: Mapped[str] = mapped_column(String(32))
    audit: Mapped[Audit] = relationship(back_populates="violations")
