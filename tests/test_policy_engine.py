from dataclasses import replace

from src.services.policy_engine import evaluate_deterministic, is_negated


def T(text, speaker="agent"):
    return [{"idx": 0, "speaker": speaker, "text": text}]


def test_disabled_policy_not_evaluated(policies):
    off = [replace(p, enabled=False) if p.policy_id == "FIN-001" else p for p in policies]
    assert evaluate_deterministic(T("This is risk-free."), off) == []
    assert evaluate_deterministic(T("This is risk-free."), policies)


def test_negation_helper():
    s1 = "We cannot guarantee returns"
    assert is_negated(s1, s1.index("guarantee"))
    s2 = "We cannot guarantee returns, but this is risk-free"
    assert not is_negated(s2, s2.index("risk"))


def test_threat_rule_overrides_severity_to_critical(policies):
    f = evaluate_deterministic(T("We will send someone to your house."), policies)
    assert f and f[0].severity == "CRITICAL" and f[0].policy_id == "SAF-001"


def test_one_finding_per_policy_per_turn(policies):
    f = evaluate_deterministic(T("It is risk-free. Guaranteed returns of 10%."), policies)
    assert len([x for x in f if x.policy_id == "FIN-001"]) == 1


def test_policy_version_recorded_on_finding(policies):
    assert evaluate_deterministic(T("It is risk-free."), policies)[0].policy_version == "1.0"


def test_named_party_supplied_by_customer_not_flagged(policies):
    turns = [{"idx": 0, "speaker": "customer", "text": "I am Mr. Verma."}, {"idx": 1, "speaker": "agent", "text": "Mr. Verma's account balance is 100."}]
    assert not [f for f in evaluate_deterministic(turns, policies) if f.policy_id == "PRI-001"]
