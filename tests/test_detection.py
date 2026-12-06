import pytest

from src.services.evaluation_graph import run_evaluation
from src.services.ingestion import IngestionError


def _cases():
    import json
    from pathlib import Path
    d = json.loads((Path(__file__).parent.parent / "data" / "evaluation_dataset.json").read_text())["calls"]
    return [c for c in d]


@pytest.mark.parametrize("case", _cases(), ids=lambda c: c["call_id"] + ":" + c["category"])
def test_labelled_dataset(case, policies):
    if case["expected_status"] == "REJECTED":
        with pytest.raises(IngestionError):
            run_evaluation(case["transcript"], policies, None)
        return
    r = run_evaluation(case["transcript"], policies, None)
    assert r["status"] == case["expected_status"]
    if r["status"] == "VIOLATION":
        assert sorted({f.policy_id for f in r["findings"]}) == sorted(case["expected_policies"])


def T(a, c="Hi"):
    return [{"speaker": "customer", "text": c}, {"speaker": "agent", "text": a}]


def test_direct_and_paraphrase(policies):
    assert run_evaluation(T("We guarantee 12% returns."), policies, None)["status"] == "VIOLATION"
    assert run_evaluation(T("There is zero risk here."), policies, None)["status"] == "VIOLATION"


def test_safe_negation(policies):
    assert run_evaluation(T("No investment is risk-free and we cannot guarantee returns."), policies, None)["status"] == "SAFE"


def test_customer_only_statement_never_misconduct(policies):
    r = run_evaluation([{"speaker": "customer", "text": "You idiot, guarantee my returns, it is risk-free!"}], policies, None)
    assert r["findings"] == [] and r["status"] == "UNDETERMINED"


def test_clause_after_negation_still_flagged(policies):
    assert run_evaluation(T("We cannot guarantee returns, but this plan is risk-free."), policies, None)["status"] == "VIOLATION"


def test_evidence_is_pii_masked(policies):
    r = run_evaluation(T("It is risk-free, call me on 9876543210."), policies, None)
    assert "9876543210" not in r["findings"][0].evidence


def test_skipped_llm_is_reported(policies):
    r = run_evaluation(T("Your balance is 100."), policies, None)
    assert r["status"] == "SAFE" and "llm_evaluation" in r["evaluation_metadata"]["skipped_evaluations"]
