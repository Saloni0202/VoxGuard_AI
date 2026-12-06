"""Decision logic + invariant verification (pure functions, no I/O)."""
from dataclasses import dataclass, field

from ..config import settings
from .policy_engine import ACTION_BY_SEVERITY, Finding, PolicyView

ORDER = ["LOW", "MEDIUM", "HIGH", "CRITICAL"]
INVARIANTS_CHECKED = ["I1", "I2", "I5", "I6", "I7"]


@dataclass
class Decision:
    status: str
    findings: list[Finding]
    reasons: list[str] = field(default_factory=list)
    invariant_failures: list[str] = field(default_factory=list)


def llm_to_findings(llm_findings, policies: list[PolicyView], turns: list[dict]) -> list[Finding]:
    active = {p.policy_id: p for p in policies if p.enabled}
    agent_text = [(t["idx"], t["text"].lower()) for t in turns if t["speaker"] == "agent"]
    out = []
    for lf in llm_findings:
        if not lf.violation_detected or lf.policy_id not in active:
            continue  # unknown / disabled policy ids from the LLM are ignored (I6)
        pol = active[lf.policy_id]
        ev = lf.evidence.lower().strip()
        turn_idx = next((i for i, t in agent_text if ev and ev in t), -1)
        grounded = turn_idx != -1
        sev = min(lf.severity or pol.severity, "HIGH", key=ORDER.index)  # LLM-only findings never CRITICAL
        confirmed = grounded and lf.confidence >= settings.llm_min_confidence
        out.append(Finding(pol.policy_id, pol.version, sev, lf.confidence, confirmed, turn_idx, "LLM",
                           lf.evidence, lf.explanation + ("" if grounded else " [evidence not found in agent turns]"),
                           lf.recommended_action if confirmed else "REVIEW"))
    return out


def decide(turns: list[dict], det: list[Finding], llm_status: str, llm_findings: list[Finding],
           policies: list[PolicyView], injections: list[dict]) -> Decision:
    agent_turns = [t for t in turns if t["speaker"] == "agent"]
    if not turns:
        return Decision("UNDETERMINED", [], ["Empty transcript: nothing to audit."])
    if not agent_turns:
        return Decision("UNDETERMINED", [], ["No agent turns: customer-only statements are not agent misconduct (I2)."])

    findings = list(det)
    det_policies = {f.policy_id for f in det}
    for lf in llm_findings:
        if lf.policy_id in det_policies:  # corroboration, not a duplicate record (I8)
            for f in findings:
                if f.policy_id == lf.policy_id and f.source == "DETERMINISTIC":
                    f.explanation += " (LLM corroborated)"
                    break
        else:
            findings.append(lf)

    reasons: list[str] = []
    if any(f.confirmed for f in findings):
        return Decision("VIOLATION", findings, ["At least one confirmed policy violation."])
    if findings:
        reasons.append("Low-confidence findings require human review.")
    if llm_status == "FAILED":
        reasons.append("LLM evaluation was configured but failed; evaluation incomplete.")
    mandatory = [p.policy_id for p in policies if p.enabled and p.llm_mandatory]
    if mandatory and llm_status != "COMPLETED":
        reasons.append(f"Policies {mandatory} require LLM evaluation, which did not complete.")
    if any(i["speaker"] == "agent" for i in injections):
        reasons.append("Instruction-like text appeared in an agent turn; manual review advised.")
    if reasons:
        return Decision("REVIEW_REQUIRED", findings, reasons)
    return Decision("SAFE", findings, ["No violations found by completed evaluations."])


def verify_invariants(decision: Decision, det: list[Finding], policies: list[PolicyView], turns: list[dict],
                      metadata: dict, policy_snapshot: list[dict]) -> Decision:
    """Runtime enforcement of invariants on the final result. Fixes unsafe outcomes rather than hiding them."""
    fails = []
    active_ids = {p.policy_id for p in policies if p.enabled}
    confirmed_crit_det = [f for f in det if f.confirmed and f.severity == "CRITICAL" and f.policy_id in active_ids]
    confirmed_any = [f for f in decision.findings if f.confirmed]
    if (confirmed_crit_det or confirmed_any) and decision.status in ("SAFE", "REVIEW_REQUIRED", "UNDETERMINED"):
        fails.append("I1/I7: confirmed violation not reflected in status")
        decision.status = "VIOLATION"
    for f in confirmed_crit_det:  # I7: LLM cannot remove deterministic critical findings
        if not any(x.policy_id == f.policy_id and x.turn_index == f.turn_index and x.source == "DETERMINISTIC" for x in decision.findings):
            fails.append("I7: deterministic critical finding missing"); decision.findings.append(f)
            decision.status = "VIOLATION"
    agent_idx = {t["idx"] for t in turns if t["speaker"] == "agent"}
    if any(f.turn_index != -1 and f.turn_index not in agent_idx for f in decision.findings):
        fails.append("I2: finding attributed to a non-agent turn")
        decision.findings = [f for f in decision.findings if f.turn_index == -1 or f.turn_index in agent_idx]
    if any(f.policy_id not in active_ids for f in decision.findings):
        fails.append("I6: finding for disabled/unknown policy")
        decision.findings = [f for f in decision.findings if f.policy_id in active_ids]
    if not policy_snapshot or "evaluations" not in metadata:
        fails.append("I5: missing policy references or evaluation metadata")
        if decision.status == "SAFE":
            decision.status = "REVIEW_REQUIRED"
    if fails:
        decision.invariant_failures = fails
        decision.reasons = decision.reasons + [f"Invariant corrected: {x}" for x in fails]
    return decision
