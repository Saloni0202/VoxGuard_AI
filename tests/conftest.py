import os
import tempfile

_tmp = tempfile.mkdtemp(prefix="voxguard_test_")
os.environ.update(DATABASE_URL=f"sqlite:///{_tmp}/test.db", QUEUE_MODE="sync", LLM_PROVIDER="none", LLM_API_KEY="")

import json  # noqa: E402
from pathlib import Path  # noqa: E402

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from src.database import Base, SessionLocal, engine  # noqa: E402
from src.main import app  # noqa: E402
from src.schemas import LLMFinding  # noqa: E402
from src.seed import seed_policies  # noqa: E402
from src.services.audit_service import load_policies  # noqa: E402
from src.services.llm_evaluator import BaseLLMEvaluator, LLMError  # noqa: E402

DATA = Path(__file__).resolve().parent.parent / "data"


@pytest.fixture(autouse=True)
def fresh_db():
    from src import models  # noqa: F401
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    seed_policies()
    yield


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture
def policies():
    with SessionLocal() as db:
        return load_policies(db)


@pytest.fixture(scope="session")
def dataset():
    return json.loads((DATA / "evaluation_dataset.json").read_text())["calls"]


class MockLLM(BaseLLMEvaluator):
    name, model = "mock", "mock-1"

    def __init__(self, findings=None, error: str | None = None):
        self.findings, self.error, self.calls = findings or [], error, []

    def evaluate(self, masked_turns, passages, policy_ids):
        self.calls.append(masked_turns)
        if self.error:
            raise LLMError(self.error, "mock")
        return self.findings


def llm_finding(policy_id="FIN-001", severity="CRITICAL", confidence=0.95, evidence="", violation=True):
    return LLMFinding(violation_detected=violation, policy_id=policy_id, severity=severity, confidence=confidence,
                      evidence=evidence, explanation="mock", recommended_action="ESCALATE")


def payload(call_id="c1", agent_text="Hello, how can I help?", customer_text="Hi", agent_id="agent-1"):
    return {"call_id": call_id, "agent_id": agent_id,
            "transcript": [{"speaker": "customer", "text": customer_text}, {"speaker": "agent", "text": agent_text}]}
