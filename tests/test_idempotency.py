from concurrent.futures import ThreadPoolExecutor

from sqlalchemy import func, select

from conftest import payload
from src.database import SessionLocal
from src.models import Audit, Call, Violation
from src.schemas import CallIn
from src.services.audit_service import ConflictError, process_call, process_with_retry, submit_call

BAD = "This investment is risk-free with guaranteed returns."


def _submit(cid, text=BAD):
    with SessionLocal() as db:
        return submit_call(db, CallIn(**payload(cid, text)))[1]


def test_sequential_duplicate_submit():
    assert _submit("x") is True and _submit("x") is False


def test_conflicting_content_rejected():
    _submit("x")
    try:
        _submit("x", "other text")
        assert False, "expected ConflictError"
    except ConflictError:
        pass


def test_concurrent_submissions_create_one_call():
    with ThreadPoolExecutor(8) as ex:
        created = list(ex.map(lambda _: _submit("race"), range(16)))
    assert created.count(True) == 1
    with SessionLocal() as db:
        assert db.scalar(select(func.count(Call.id))) == 1


def test_concurrent_processing_creates_one_audit():
    _submit("cp")
    with ThreadPoolExecutor(8) as ex:
        results = list(ex.map(lambda _: process_call("cp", None), range(8)))
    assert results.count("COMPLETED") == 1 and results.count("SKIPPED") == 7
    with SessionLocal() as db:
        assert db.scalar(select(func.count(Audit.id))) == 1 and db.scalar(select(func.count(Violation.id))) == 1


def test_processing_completed_call_is_noop():
    _submit("done")
    assert process_with_retry("done", None) == "COMPLETED"
    assert process_with_retry("done", None) == "SKIPPED"


def test_retry_after_transient_failure_succeeds_without_duplicates(monkeypatch):
    _submit("flaky")
    import src.services.audit_service as svc
    real, state = svc.run_evaluation, {"n": 0}

    def flaky(*a, **k):
        state["n"] += 1
        if state["n"] < 3:
            raise RuntimeError("transient")
        return real(*a, **k)
    monkeypatch.setattr(svc, "run_evaluation", flaky)
    assert process_with_retry("flaky", None) == "COMPLETED"
    with SessionLocal() as db:
        c = db.scalar(select(Call).where(Call.call_id == "flaky"))
        assert c.attempts == 3 and db.scalar(select(func.count(Audit.id))) == 1 and db.scalar(select(func.count(Violation.id))) == 1


def test_batch_with_repeated_ids_one_audit_each(client):
    calls = [payload(f"k{i % 3}", BAD) for i in range(9)]
    j = client.post("/api/v1/calls/batch", json={"calls": calls}).json()
    assert len(j["accepted"]) == 3 and len(j["duplicates"]) == 6
    with SessionLocal() as db:
        assert db.scalar(select(func.count(Audit.id))) == 3
