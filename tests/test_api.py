from conftest import payload

BAD = "This investment is risk-free with guaranteed returns."


def test_health_and_ready(client):
    assert client.get("/health").json() == {"status": "ok"}
    assert client.get("/ready").json() == {"status": "ready"}


def test_create_call_returns_audit(client):
    r = client.post("/api/v1/calls", json=payload("a", BAD))
    assert r.status_code == 201 and r.json()["audit"]["status"] == "VIOLATION" and r.json()["duplicate"] is False


def test_duplicate_returns_200_and_conflict_409(client):
    client.post("/api/v1/calls", json=payload("a", BAD))
    assert client.post("/api/v1/calls", json=payload("a", BAD)).status_code == 200
    assert client.post("/api/v1/calls", json=payload("a", "Different text")).status_code == 409


def test_invalid_inputs_422(client):
    assert client.post("/api/v1/calls", json={"call_id": "x"}).status_code == 422
    bad = payload("b"); bad["transcript"][0]["speaker"] = "robot"
    assert client.post("/api/v1/calls", json=bad).status_code == 422
    assert client.post("/api/v1/calls", json=payload("bad id with spaces")).status_code == 422
    assert client.get("/api/v1/calls?page=0").status_code == 422


def test_empty_transcript_is_undetermined(client):
    r = client.post("/api/v1/calls", json={"call_id": "e", "agent_id": "a", "transcript": []})
    assert r.status_code == 201 and r.json()["audit"]["status"] == "UNDETERMINED"


def test_batch_reports_accepted_duplicates_rejected(client):
    ok1, ok2 = payload("b1", BAD), payload("b2", "Hello")
    body = {"calls": [ok1, ok2, ok1, {"call_id": "b3"}, {**payload("b4"), "transcript": [{"speaker": "x", "text": "y"}]}]}
    r = client.post("/api/v1/calls/batch", json=body)
    assert r.status_code == 202
    j = r.json()
    assert sorted(j["accepted"]) == ["b1", "b2"] and j["duplicates"] == ["b1"] and len(j["rejected"]) == 2
    assert client.get("/api/v1/calls/b1/audit").json()["status"] == "VIOLATION"


def test_list_filter_paginate(client):
    for i in range(5):
        client.post("/api/v1/calls", json=payload(f"l{i}", BAD if i % 2 == 0 else "Hello"))
    r = client.get("/api/v1/calls?page_size=2").json()
    assert r["total"] == 5 and len(r["items"]) == 2
    assert client.get("/api/v1/calls?audit_status=VIOLATION").json()["total"] == 3
    assert client.get("/api/v1/calls?search=l3").json()["total"] == 1
    assert client.get("/api/v1/calls?severity=CRITICAL").json()["total"] == 3


def test_get_call_flags_agent_turns_and_404(client):
    client.post("/api/v1/calls", json=payload("g", BAD))
    t = client.get("/api/v1/calls/g").json()["transcript"]
    assert [x["flagged"] for x in t] == [False, True]
    assert client.get("/api/v1/calls/nope").status_code == 404
    assert client.get("/api/v1/calls/nope/audit").status_code == 404


def test_audits_endpoints_and_report(client):
    aid = client.post("/api/v1/calls", json=payload("r", BAD)).json()["audit"]["audit_id"]
    assert client.get("/api/v1/audits?status=VIOLATION").json()["total"] == 1
    assert client.get("/api/v1/audits?policy_id=FIN-001").json()["total"] == 1
    assert client.get("/api/v1/audits?policy_id=PRI-001").json()["total"] == 0
    rep = client.get(f"/api/v1/audits/{aid}/report")
    assert rep.status_code == 200 and "FIN-001" in rep.text and "Risk score" in rep.text
    assert client.get("/api/v1/audits/9999").status_code == 404


def test_policy_crud_and_versioning(client):
    ps = client.get("/api/v1/policies").json()
    assert len(ps) == 6 and all(p["version"] == "1.0" for p in ps)
    new = {"policy_id": "TST-001", "name": "T", "description": "d", "severity": "LOW"}
    assert client.post("/api/v1/policies", json=new).status_code == 201
    assert client.post("/api/v1/policies", json=new).status_code == 409
    assert client.post("/api/v1/policies", json={**new, "policy_id": "bad"}).status_code == 422
    p = client.patch("/api/v1/policies/TST-001", json={"enabled": False}).json()
    assert p["enabled"] is False and p["version"] == "1.1"
    assert client.patch("/api/v1/policies/TST-001", json={"enabled": False}).json()["version"] == "1.1"  # no-op: no bump
    assert client.patch("/api/v1/policies/ZZZ-999", json={}).status_code == 404


def test_analytics_match_database(client):
    client.post("/api/v1/calls", json=payload("s", "Hello"))
    client.post("/api/v1/calls", json=payload("v", BAD, agent_id="agent-2"))
    o = client.get("/api/v1/analytics/overview").json()
    assert (o["total_calls"], o["processed_calls"], o["safe_calls"], o["violations"], o["critical_violations"]) == (2, 2, 1, 1, 1)
    assert o["compliance_rate"] == 0.5 and o["avg_processing_ms"] is not None
    v = client.get("/api/v1/analytics/violations").json()
    assert v["by_policy"][0]["policy_id"] == "FIN-001" and v["by_severity"]["CRITICAL"] == 1
    assert sum(t["audits"] for t in client.get("/api/v1/analytics/trends").json()) == 2
    ag = {a["agent_id"]: a for a in client.get("/api/v1/analytics/agents").json()}
    assert ag["agent-2"]["violation_rate"] == 1.0 and ag["agent-1"]["violation_rate"] == 0


def test_analytics_empty_state(client):
    o = client.get("/api/v1/analytics/overview").json()
    assert o["total_calls"] == 0 and o["compliance_rate"] is None and o["avg_processing_ms"] is None
