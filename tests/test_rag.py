from dataclasses import replace

from src.services.rag_retriever import PolicyRetriever


def test_retrieves_relevant_policy(policies):
    r = PolicyRetriever(policies).retrieve("the agent promised guaranteed returns and said risk free")
    assert r[0]["policy_id"] == "FIN-001"
    assert {"policy_id", "version", "passage", "similarity", "name"} <= set(r[0])
    assert r[0]["version"] == "1.0" and 0 < r[0]["similarity"] <= 1.0001


def test_retrieves_privacy_and_abuse(policies):
    ret = PolicyRetriever(policies)
    assert ret.retrieve("disclosed another customer's balance and account address")[0]["policy_id"] == "PRI-001"
    assert ret.retrieve("insulted and threatened the customer")[0]["policy_id"] == "SAF-001"


def test_disabled_policy_not_retrievable(policies):
    off = [replace(p, enabled=False) if p.policy_id == "FIN-001" else p for p in policies]
    assert all(x["policy_id"] != "FIN-001" for x in PolicyRetriever(off).retrieve("guaranteed returns risk free"))


def test_empty_and_unrelated_query(policies):
    ret = PolicyRetriever(policies)
    assert ret.retrieve("") == [] and ret.retrieve("zzzz qqqq") == []


def test_deterministic_ordering(policies):
    q = "guaranteed returns"
    assert PolicyRetriever(policies).retrieve(q) == PolicyRetriever(policies).retrieve(q)
