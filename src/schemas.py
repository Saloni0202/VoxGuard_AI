from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

Severity = Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"]
AuditStatus = Literal["SAFE", "VIOLATION", "REVIEW_REQUIRED", "UNDETERMINED", "FAILED"]


class Turn(BaseModel):
    speaker: str
    text: str


class CallIn(BaseModel):
    call_id: str = Field(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9_.:\-]+$")
    agent_id: str = Field(min_length=1, max_length=128)
    transcript: list[Turn]
    metadata: dict[str, Any] = Field(default_factory=dict)


class BatchIn(BaseModel):
    calls: list[dict[str, Any]] = Field(min_length=1, max_length=1000)


class LLMFinding(BaseModel):
    """Validated LLM output (provider-independent contract)."""
    model_config = ConfigDict(extra="ignore")
    violation_detected: bool
    policy_id: str | None = None
    severity: Severity | None = None
    confidence: float = Field(ge=0.0, le=1.0)
    evidence: str = ""
    explanation: str = ""
    recommended_action: Literal["NONE", "REVIEW", "ESCALATE", "BLOCK"] = "REVIEW"

    @field_validator("evidence", "explanation")
    @classmethod
    def _trim(cls, v: str) -> str:
        return v[:1000]


class LLMResponse(BaseModel):
    model_config = ConfigDict(extra="ignore")
    findings: list[LLMFinding] = Field(default_factory=list, max_length=20)


class PolicyIn(BaseModel):
    policy_id: str = Field(pattern=r"^[A-Z]{2,5}-\d{3}$")
    name: str
    description: str
    severity: Severity
    criteria: list[str] = Field(default_factory=list)
    enabled: bool = True
    llm_mandatory: bool = False


class PolicyPatch(BaseModel):
    name: str | None = None
    description: str | None = None
    severity: Severity | None = None
    criteria: list[str] | None = None
    enabled: bool | None = None
    llm_mandatory: bool | None = None


class PolicyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    policy_id: str
    name: str
    description: str
    severity: str
    version: str
    enabled: bool
    criteria: list[str]
    llm_mandatory: bool
    updated_at: datetime
