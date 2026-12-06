"""LangGraph evaluation workflow: preprocess -> pii -> retrieval -> deterministic -> llm -> decision -> invariants -> result."""
import logging
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph

from . import decision_engine as de
from . import risk_scorer
from .ingestion import normalize_call
from .llm_evaluator import BaseLLMEvaluator, LLMError
from .pii_detector import mask_turns
from .policy_engine import PolicyView, detect_injections, evaluate_deterministic
from .rag_retriever import PolicyRetriever

log = logging.getLogger(__name__)


class State(TypedDict, total=False):
    raw_turns: list
    policies: list
    turns: list
    empty: bool
    injections: list
    masked_turns: list
    pii_counts: dict
    retrieved: list
    det_findings: list
    llm_status: str
    llm_error: str
    llm_findings: list
    decision: Any
    result: dict


def build_graph(llm: BaseLLMEvaluator | None):
    def preprocess_node(s: State):
        n = normalize_call(s["raw_turns"])
        return {"turns": n.turns, "empty": n.empty, "injections": detect_injections(n.turns)}

    def pii_detection_node(s: State):
        masked, counts = mask_turns(s["turns"])
        return {"masked_turns": masked, "pii_counts": counts}

    def policy_retrieval_node(s: State):
        retriever = PolicyRetriever(s["policies"])
        query = " ".join(t["text"] for t in s["masked_turns"] if t["speaker"] == "agent")
        return {"retrieved": retriever.retrieve(query, top_k=3) if query else []}

    def deterministic_evaluation_node(s: State):
        return {"det_findings": evaluate_deterministic(s["turns"], s["policies"])}

    def llm_evaluation_node(s: State):
        if llm is None:
            return {"llm_status": "SKIPPED", "llm_findings": []}
        if not any(t["speaker"] == "agent" for t in s["turns"]):
            return {"llm_status": "SKIPPED", "llm_findings": []}
        active = [p.policy_id for p in s["policies"] if p.enabled]
        passages = s["retrieved"] or [{"policy_id": p.policy_id, "version": p.version, "passage": p.description}
                                      for p in s["policies"] if p.enabled]
        try:
            raw = llm.evaluate(s["masked_turns"], passages, active)  # masked PII only leaves the process
            found = de.llm_to_findings(raw, s["policies"], s["masked_turns"])
            return {"llm_status": "COMPLETED", "llm_findings": found}
        except LLMError as e:
            log.warning("LLM evaluation failed: %s", e.kind)
            return {"llm_status": "FAILED", "llm_error": e.kind, "llm_findings": []}
        except Exception as e:  # never let provider bugs crash or silently pass an audit
            log.warning("LLM evaluation crashed: %s", type(e).__name__)
            return {"llm_status": "FAILED", "llm_error": type(e).__name__, "llm_findings": []}

    def decision_node(s: State):
        return {"decision": de.decide(s["turns"], s["det_findings"], s["llm_status"], s["llm_findings"],
                                      s["policies"], s["injections"])}

    def _metadata(s: State):
        skipped = []
        if s["llm_status"] == "SKIPPED":
            skipped.append("llm_evaluation")
        return {"evaluations": {"deterministic": "COMPLETED", "rag": "COMPLETED", "llm": s["llm_status"]},
                "skipped_evaluations": skipped, "llm_error": s.get("llm_error"),
                "llm_model": getattr(llm, "model", None) if llm else None,
                "pii_detected": s["pii_counts"], "injection_attempts": s["injections"],
                "invariants_checked": de.INVARIANTS_CHECKED,
                "confidence_note": "Confidence values are heuristic/self-reported, not calibrated."}

    def invariant_verification_node(s: State):
        snap = [p.snapshot() for p in s["policies"]]
        d = de.verify_invariants(s["decision"], s["det_findings"], s["policies"], s["turns"], _metadata(s), snap)
        return {"decision": d}

    def audit_result_node(s: State):
        d = s["decision"]
        sc = risk_scorer.score(d.findings)
        meta = _metadata(s)
        meta["invariant_failures"] = d.invariant_failures
        meta["decision_reasons"] = d.reasons
        n_conf = sum(1 for f in d.findings if f.confirmed)
        summary = f"{d.status}: {n_conf} confirmed and {len(d.findings) - n_conf} uncertain finding(s). " + " ".join(d.reasons[:2])
        return {"result": {"status": d.status, "findings": d.findings, **sc, "summary": summary,
                           "policy_snapshot": [p.snapshot() for p in s["policies"]],
                           "retrieved_policies": s["retrieved"], "evaluation_metadata": meta}}

    g = StateGraph(State)
    nodes = [("preprocess_node", preprocess_node), ("pii_detection_node", pii_detection_node),
             ("policy_retrieval_node", policy_retrieval_node), ("deterministic_evaluation_node", deterministic_evaluation_node),
             ("llm_evaluation_node", llm_evaluation_node), ("decision_node", decision_node),
             ("invariant_verification_node", invariant_verification_node), ("audit_result_node", audit_result_node)]
    for name, fn in nodes:
        g.add_node(name, fn)
    g.add_edge(START, nodes[0][0])
    for (a, _), (b, _) in zip(nodes, nodes[1:]):
        g.add_edge(a, b)
    g.add_edge(nodes[-1][0], END)
    return g.compile()


def run_evaluation(raw_turns: list, policies: list[PolicyView], llm: BaseLLMEvaluator | None) -> dict:
    out = build_graph(llm).invoke({"raw_turns": raw_turns, "policies": policies})
    return out["result"]
