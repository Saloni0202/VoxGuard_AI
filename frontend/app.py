"""VoxGuard AI dashboard. Every number shown comes from the backend API (no hardcoded statistics)."""
import json
import os
from pathlib import Path

import pandas as pd
import plotly.express as px
import requests
import streamlit as st

API = os.environ.get("API_URL", "http://localhost:8000").rstrip("/")
SEV_COLORS = {"LOW": "#8bb8e8", "MEDIUM": "#f2c14e", "HIGH": "#ee8434", "CRITICAL": "#c0392b"}
STATUS_ICON = {"SAFE": "🟢", "VIOLATION": "🔴", "REVIEW_REQUIRED": "🟠", "UNDETERMINED": "⚪", "FAILED": "⚫"}

st.set_page_config(page_title="VoxGuard AI", page_icon="🛡️", layout="wide")
st.markdown("<style>.block-container{padding-top:1.5rem} [data-testid=stMetricValue]{font-size:1.7rem}</style>", unsafe_allow_html=True)


def api(method, path, **kw):
    try:
        r = requests.request(method, f"{API}{path}", timeout=30, **kw)
        r.raise_for_status()
        return r.json() if "json" in r.headers.get("content-type", "") else r.text
    except requests.HTTPError as e:
        st.error(f"API error {e.response.status_code}: {e.response.text[:300]}")
    except requests.RequestException as e:
        st.error(f"Cannot reach the VoxGuard API at {API}: {e}")
    return None


def need_data(obj):
    if not obj:
        st.info("No data yet. Use **Load sample calls** in the sidebar (or POST to /api/v1/calls).")
        return False
    return True


st.sidebar.title("🛡️ VoxGuard AI")
st.sidebar.caption("Independent audit of AI voice-agent transcripts. Policies are illustrative, not Yubi's.")
page = st.sidebar.radio("Navigate", ["Overview", "Call Audits", "Violation Analytics", "Policy Management", "Audit Details"])
if st.sidebar.button("Load sample calls"):
    f = Path(__file__).resolve().parent.parent / "data" / "sample_transcripts.json"
    if f.exists():
        res = api("POST", "/api/v1/calls/batch", json={"calls": json.loads(f.read_text())["calls"][:1000]})
        if res:
            st.sidebar.success(f"accepted {len(res['accepted'])}, duplicates {len(res['duplicates'])}, rejected {len(res['rejected'])}")
    else:
        st.sidebar.error("sample_transcripts.json not found next to the frontend")
if st.sidebar.button("Refresh"):
    st.rerun()

if page == "Overview":
    st.title("Overview")
    o = api("GET", "/api/v1/analytics/overview")
    if o:
        c = st.columns(4)
        c[0].metric("Total calls", o["total_calls"]); c[1].metric("Processed", o["processed_calls"])
        c[2].metric("Safe", o["safe_calls"]); c[3].metric("Violations", o["violations"])
        c = st.columns(4)
        c[0].metric("Critical violations", o["critical_violations"]); c[1].metric("Review required", o["review_required"])
        c[2].metric("Compliance rate", "n/a" if o["compliance_rate"] is None else f"{o['compliance_rate']:.1%}")
        c[3].metric("Avg processing", "n/a" if o["avg_processing_ms"] is None else f"{o['avg_processing_ms']} ms")
        st.caption(f"Undetermined: {o['undetermined']} · Failed: {o['failed_calls']} · Queued/processing: {o['queued_calls']}. "
                   "Compliance rate = SAFE audits ÷ processed calls.")
        if need_data(o["total_calls"]):
            l, r = st.columns(2)
            sev = o["severity_distribution"]
            if sev:
                l.plotly_chart(px.bar(x=list(sev), y=list(sev.values()), color=list(sev), color_discrete_map=SEV_COLORS,
                                      labels={"x": "Severity", "y": "Audits"}, title="Severity distribution (violations)"), width="stretch")
            else:
                l.info("No violations recorded.")
            v = api("GET", "/api/v1/analytics/violations")
            if v and v["by_policy"]:
                df = pd.DataFrame(v["by_policy"])
                r.plotly_chart(px.bar(df, x="policy_id", y=["confirmed", "needs_review"], barmode="stack", title="Findings by policy category",
                                      labels={"value": "Findings", "policy_id": "Policy"}), width="stretch")
            st.subheader("Recent flagged calls")
            rows = []
            for s in ("VIOLATION", "REVIEW_REQUIRED"):
                d = api("GET", f"/api/v1/audits?status={s}&page_size=10")
                rows += (d or {}).get("items", [])
            rows = sorted(rows, key=lambda a: a["created_at"], reverse=True)[:10]
            if rows:
                st.dataframe(pd.DataFrame([{"call_id": a["call_id"], "agent": a["agent_id"], "status": a["status"], "severity": a["max_severity"],
                                            "risk": a["risk_score"], "policies": ", ".join(sorted({v["policy_id"] for v in a["violations"]}))} for a in rows]),
                             width="stretch", hide_index=True)
            else:
                st.info("No flagged calls.")

elif page == "Call Audits":
    st.title("Call Audits")
    c = st.columns(4)
    search = c[0].text_input("Search call/agent id")
    status = c[1].selectbox("Audit status", ["", "SAFE", "VIOLATION", "REVIEW_REQUIRED", "UNDETERMINED"])
    sev = c[2].selectbox("Max severity", ["", "LOW", "MEDIUM", "HIGH", "CRITICAL"])
    page_no = c[3].number_input("Page", 1, 10000, 1)
    params = {k: v for k, v in {"search": search, "audit_status": status, "severity": sev, "page": page_no, "page_size": 20}.items() if v}
    d = api("GET", "/api/v1/calls", params=params)
    if d:
        st.caption(f"{d['total']} matching calls")
        if need_data(d["items"]):
            df = pd.DataFrame(d["items"])[["call_id", "agent_id", "status", "audit_status", "max_severity", "risk_score", "created_at"]]
            st.dataframe(df, width="stretch", hide_index=True)
            sel = st.selectbox("Inspect call", [i["call_id"] for i in d["items"]])
            call = api("GET", f"/api/v1/calls/{sel}")
            if call:
                st.session_state["selected_call"] = sel
                st.markdown("**Transcript** (flagged agent messages highlighted)")
                for t in call["transcript"]:
                    who = "🧑 Customer" if t["speaker"] == "customer" else "🤖 Agent"
                    st.markdown(f"{'🚩 ' if t['flagged'] else ''}**{who}:** " + (f":red[{t['text']}]" if t["flagged"] else t["text"]))
                a = api("GET", f"/api/v1/calls/{sel}/audit")
                if a:
                    for v in a["violations"]:
                        st.warning(f"**{v['policy_id']}** ({v['severity']}, {'confirmed' if v['confirmed'] else 'needs review'}) — {v['explanation']}\n\nEvidence: “{v['evidence']}”")

elif page == "Violation Analytics":
    st.title("Violation Analytics")
    v = api("GET", "/api/v1/analytics/violations")
    if v and need_data(v["by_policy"]):
        l, r = st.columns(2)
        l.plotly_chart(px.bar(pd.DataFrame(v["by_policy"]), x="policy_id", y=["confirmed", "needs_review"], barmode="group", title="Policy-wise findings"), width="stretch")
        if v["by_severity"]:
            r.plotly_chart(px.pie(names=list(v["by_severity"]), values=list(v["by_severity"].values()), color=list(v["by_severity"]),
                                  color_discrete_map=SEV_COLORS, title="Confirmed findings by severity"), width="stretch")
        t = api("GET", "/api/v1/analytics/trends")
        if t:
            st.plotly_chart(px.line(pd.DataFrame(t), x="date", y=["audits", "violations", "review_required"], markers=True, title="Daily trend"), width="stretch")
        ag = api("GET", "/api/v1/analytics/agents")
        if ag:
            st.subheader("Agent-wise statistics")
            st.dataframe(pd.DataFrame(ag), width="stretch", hide_index=True)

elif page == "Policy Management":
    st.title("Policy Management")
    st.caption("Any change creates a new policy version. Past audits keep the version they were evaluated with.")
    for p in api("GET", "/api/v1/policies") or []:
        with st.expander(f"{p['policy_id']} · {p['name']} · v{p['version']} · {p['severity']} · {'enabled' if p['enabled'] else 'DISABLED'}"):
            st.write(p["description"])
            for c in p["criteria"]:
                st.markdown(f"- {c}")
            st.caption(f"Updated {p['updated_at']} · LLM mandatory: {p['llm_mandatory']}")
            new = st.toggle("Enabled", value=p["enabled"], key=f"t_{p['policy_id']}")
            if new != p["enabled"] and api("PATCH", f"/api/v1/policies/{p['policy_id']}", json={"enabled": new}) is not None:
                st.rerun()

elif page == "Audit Details":
    st.title("Audit Details")
    d = api("GET", "/api/v1/audits?page_size=100")
    if d and need_data(d["items"]):
        ids = [f"{a['audit_id']} · {a['call_id']} · {a['status']}" for a in d["items"]]
        pick = st.selectbox("Audit", ids)
        a = d["items"][ids.index(pick)]
        call = api("GET", f"/api/v1/calls/{a['call_id']}")
        c = st.columns(5)
        c[0].metric("Status", f"{STATUS_ICON.get(a['status'], '')} {a['status']}"); c[1].metric("Max severity", a["max_severity"] or "—")
        c[2].metric("Risk score", a["risk_score"]); c[3].metric("Detection confidence", a["detection_confidence"])
        c[4].metric("Processing", f"{a['processing_ms']} ms")
        st.caption("Confidence is heuristic / self-reported, not calibrated. Risk score = severity weights, see README.")
        st.markdown(f"**Summary:** {a['summary']}")
        if call:
            st.subheader(f"Call {call['call_id']} · agent {call['agent_id']}")
            for t in call["transcript"]:
                st.markdown(f"{'🚩 ' if t['flagged'] else ''}**{t['speaker'].title()}:** {t['text']}")
        st.subheader("Violations")
        if a["violations"]:
            st.dataframe(pd.DataFrame(a["violations"])[["policy_id", "policy_version", "severity", "confirmed", "confidence", "source", "evidence", "explanation", "recommended_action"]],
                         width="stretch", hide_index=True)
        else:
            st.success("No findings.")
        l, r = st.columns(2)
        l.subheader("Policy references"); l.dataframe(pd.DataFrame(a["policy_snapshot"]), hide_index=True, width="stretch")
        r.subheader("Retrieved (RAG)"); r.dataframe(pd.DataFrame(a["retrieved_policies"]) if a["retrieved_policies"] else pd.DataFrame({"info": ["none retrieved"]}), hide_index=True, width="stretch")
        with st.expander("Processing information"):
            st.json(a["evaluation_metadata"])
        rep = api("GET", f"/api/v1/audits/{a['audit_id']}/report")
        if rep:
            st.download_button("Download audit report (.md)", rep, file_name=f"audit_{a['call_id']}.md")
