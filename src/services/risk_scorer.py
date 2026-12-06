"""Transparent risk scoring. Severity, confidence and risk_score are separate fields."""
from ..config import settings

ORDER = ["LOW", "MEDIUM", "HIGH", "CRITICAL"]
EXTRA_POLICY_BONUS = 10


def score(findings, weights: dict | None = None) -> dict:
    """risk = max(confirmed_score, uncertain_score), capped at 100.
    confirmed_score = max severity weight + 10 per additional distinct confirmed policy.
    uncertain_score = 0.5 * confidence * weight of the strongest unconfirmed finding (never CRITICAL-level by itself).
    """
    w = weights or settings.severity_weights
    confirmed = [f for f in findings if f.confirmed]
    uncertain = [f for f in findings if not f.confirmed]
    conf_score = 0.0
    if confirmed:
        conf_score = max(w[f.severity] for f in confirmed) + EXTRA_POLICY_BONUS * (len({f.policy_id for f in confirmed}) - 1)
    unc_score = max((0.5 * f.confidence * w[f.severity] for f in uncertain), default=0.0)
    pool = confirmed or uncertain
    max_sev = max((f.severity for f in pool), key=ORDER.index) if pool else None
    conf = round(sum(f.confidence for f in pool) / len(pool), 3) if pool else 0.0
    return {"risk_score": round(min(100.0, max(conf_score, unc_score)), 1), "max_severity": max_sev, "detection_confidence": conf}
