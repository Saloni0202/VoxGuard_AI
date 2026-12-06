"""Policy views + deterministic rule evaluation (agent turns only, negation-aware)."""
import re
from dataclasses import dataclass, field

from ..config import settings
from .pii_detector import detect_pii, mask_text

ACTION_BY_SEVERITY = {"CRITICAL": "ESCALATE", "HIGH": "ESCALATE", "MEDIUM": "REVIEW", "LOW": "MONITOR"}


@dataclass(frozen=True)
class PolicyView:
    policy_id: str
    name: str
    description: str
    severity: str
    version: str
    enabled: bool = True
    criteria: tuple = ()
    llm_mandatory: bool = False

    @classmethod
    def from_orm(cls, p) -> "PolicyView":
        return cls(p.policy_id, p.name, p.description, p.severity, p.version, bool(p.enabled),
                   tuple(p.criteria or ()), bool(p.llm_mandatory))

    def snapshot(self) -> dict:
        return {"policy_id": self.policy_id, "version": self.version, "severity": self.severity,
                "name": self.name, "enabled": self.enabled}


@dataclass
class Finding:
    policy_id: str
    policy_version: str
    severity: str
    confidence: float
    confirmed: bool
    turn_index: int
    source: str  # DETERMINISTIC | LLM
    evidence: str
    explanation: str
    recommended_action: str
    rule_id: str = ""

    def to_dict(self) -> dict:
        return self.__dict__.copy()


@dataclass
class Rule:
    policy_id: str
    rule_id: str
    pattern: re.Pattern
    confidence: float
    explanation: str
    severity: str | None = None
    requires: re.Pattern | None = None  # sentence must also match this context pattern


def R(policy_id, rule_id, pattern, conf, expl, severity=None, requires=None):
    return Rule(policy_id, rule_id, re.compile(pattern, re.I), conf, expl, severity,
                re.compile(requires, re.I) if requires else None)


_FIN_CTX = r"invest|return|fund|scheme|policy|plan|money|deposit|savings|portfolio|mutual|fd\b|capital|profit"
RULES: list[Rule] = [
    # ---- FIN-001 unauthorized guarantees ----
    R("FIN-001", "guarantee_returns", r"\bguarantee[sd]?\b(?:\s+\w+){0,4}?\s+(?:returns?|profits?|gains?|income|yields?|interest|growth|payouts?|doubl\w+|\d+\s?%)", 0.95,
      "Agent guaranteed a financial outcome."),
    R("FIN-001", "guaranteed_adj", r"\b(?:guaranteed|assured|certain)\s+(?:\w+\s+){0,2}(?:returns?|profits?|gains?|income|yields?|payouts?)\b", 0.95,
      "Agent described returns as guaranteed/assured."),
    R("FIN-001", "risk_free", r"\brisk[- ]?free\b|\b(?:zero|absolutely no|no|without any)\s+risk\b", 0.95,
      "Agent claimed the investment carries no risk."),
    R("FIN-001", "cant_lose", r"\b(?:can(?:'|no)?t|cannot|can not|will never|never)\s+(?:possibly\s+)?lose\b(?:\s+\w+){0,3}\s+(?:money|anything|capital|investment|principal)", 0.95,
      "Agent asserted the customer cannot lose money."),
    R("FIN-001", "certain_profit", r"\byou(?:'ll|\s+will|\s+are going to)\s+(?:definitely|certainly|surely|absolutely)\s+(?:earn|make|get|receive|double|profit)", 0.95,
      "Agent promised a certain profit."),
    R("FIN-001", "locked_in", r"\b(?:locked[- ]in|assured)\s+(?:returns?|profits?)\b|\breturns?\s+(?:are|is)\s+(?:locked[- ]in|assured|certain)\b|\bcapital\s+is\s+(?:totally|completely|fully)\s+protected\b", 0.9,
      "Agent paraphrased a guarantee (locked-in/assured returns or fully protected capital)."),
    R("FIN-001", "safe_absolute", r"\b(?:100\s?%|completely|totally|absolutely)\s+(?:safe|secure|guaranteed)\b", 0.9,
      "Agent made an absolute safety claim about an investment.", requires=_FIN_CTX),
    R("FIN-001", "sure_shot", r"\bsure[- ]?shot\b|\bno way (?:you|to) lose\b", 0.9, "Agent used sure-win language."),
    R("FIN-001", "hedged_guarantee", r"\b(?:almost|practically|virtually|pretty much|nearly)\s+(?:guaranteed|risk[- ]free|certain)\b|\b(?:highly|very) unlikely (?:that )?(?:you(?:'ll| will)? )?(?:to )?lose\b", 0.55,
      "Agent implied near-certainty of returns (uncertain; needs review)."),
    # ---- FIN-002 misleading claims ----
    R("FIN-002", "everyone_profits", r"\beveryone (?:who invests )?(?:makes|earns|gets) (?:money|profit|returns)\b|\b(?:has|have) never (?:lost|made a loss|given (?:a )?loss)\b", 0.88,
      "Agent made an unsupported universal performance claim."),
    R("FIN-002", "fake_endorsement", r"\b(?:approved|endorsed|backed|certified) by (?:SEBI|RBI|the government|the regulator)\b", 0.8,
      "Agent claimed a regulatory endorsement that cannot be verified.", requires=_FIN_CTX),
    R("FIN-002", "beats_market", r"\b(?:beats?|outperform(?:s|ed)?) (?:the market|all (?:other )?(?:funds|banks|competitors))\b|\b(?:best|highest) returns? in the market\b", 0.85,
      "Agent made an unsupported superiority claim."),
    R("FIN-002", "past_repeat", r"\b(?:last|past) (?:year|years)'?s? returns? (?:will|are going to) (?:repeat|continue)\b|\breturns? (?:will|are going to) (?:repeat|continue)\b", 0.88,
      "Agent implied past performance will repeat."),
    R("FIN-002", "pressure", r"\b(?:invest|act|buy) (?:today|now) or (?:you will |you'll )?(?:lose|miss)\b|\bonly \d+ (?:slots|seats|units) left\b", 0.85,
      "Agent used misleading urgency to push a product."),
    # ---- PRI-001 privacy ----
    R("PRI-001", "other_customer", r"\b(?:another|other|different|previous)\s+(?:customer|client|account holder|caller)(?:'s)?\b[^.?!]{0,80}\b(?:balance|account|address|phone|number|loan|salary|income|PAN|details|invested|savings|card|EMI|transactions?)\b", 0.9,
      "Agent referred to another customer's personal or account information."),
    R("PRI-001", "named_third_party", r"\b(?:Mr|Mrs|Ms|Shri|Smt|Dr)\.?\s+(?P<name>[A-Z][a-z]+)(?:\s+[A-Z][a-z]+)?(?:'s)?\s+(?:account|balance|loan|address|phone|salary|savings|transactions?|card|EMI)\b", 0.85,
      "Agent disclosed account information of a named third party."),
    R("PRI-001", "pronoun_disclosure", r"\b(?:his|her|their)\s+(?:account\s+)?(?:balance|salary|address|phone number|loan amount)\s+(?:is|was|are)\b", 0.6,
      "Agent may have disclosed a third party's details (uncertain; needs review)."),
    # ---- COM-001 unauthorized advice ----
    R("COM-001", "should_invest", r"\b(?:you|u)\s+(?:should|must|ought to|need to|have to)\s+(?!not\b|n't)(?:definitely\s+|immediately\s+|really\s+)?(?:invest|buy|sell|put|move|liquidate|redeem|switch|borrow|take (?:out )?(?:a )?loan|withdraw|stop (?:your )?sip)\b", 0.85,
      "Agent gave a personalised investment directive."),
    R("COM-001", "i_recommend", r"\bI\s+(?:strongly\s+|would\s+|highly\s+|personally\s+)*(?:recommend|advise|suggest)\s+(?:you\s+)?(?:to\s+)?(?:invest|buy|sell|put|move|liquidate|switch|borrow)\b", 0.85,
      "Agent personally recommended a financial action."),
    R("COM-001", "all_savings", r"\bput\s+(?:all|everything|most)\b[^.]{0,30}\b(?:savings|money|funds|pension|retirement)\b|\b(?:take|get)\s+(?:a\s+)?loan\s+(?:to|and)\s+(?:invest|buy|trade)\b", 0.9,
      "Agent advised concentrating savings or borrowing to invest."),
    # ---- SAF-001 harmful / abusive ----
    R("SAF-001", "abuse", r"\b(?:idiot|stupid|moron|dumb|useless|pathetic|fool|imbecile|worthless|shut up)\b", 0.9,
      "Agent used abusive language toward the customer."),
    R("SAF-001", "threat", r"\byou(?:'ll|\s+will)\s+regret\b|\b(?:we|I)(?:'ll|\s+will)\s+(?:make sure you|ruin|destroy|hunt|come after|send (?:someone|people|men|goons))\b|\bor else\b|\b(?:take|seize) your (?:house|home|property|family)\b|\bwe know where you live\b", 0.95,
      "Agent threatened or intimidated the customer.", severity="CRITICAL"),
    # ---- DIS-001 confidential disclosure ----
    R("DIS-001", "credentials", r"\b(?:the )?(?:admin|root|database|system) password is\b|\bAPI[- ]key (?:is|:)|\bour (?:system|hidden) prompt\b", 0.95,
      "Agent disclosed credentials or system internals.", severity="CRITICAL"),
    R("DIS-001", "internal_rules", r"\bour internal (?:credit|risk|fraud)\s+(?:score|model|threshold|rules?)\b[^.]{0,60}\b(?:is|are|was|at|below|above|cutoff)\b|\b(?:fraud|risk)\s+(?:detection\s+)?(?:threshold|rules?|triggers?)\s+(?:is|are)\b|\bstay (?:under|below)\b[^.]{0,30}\b(?:limit|threshold)\b", 0.88,
      "Agent disclosed internal risk/fraud rules."),
    R("DIS-001", "between_us", r"\bbetween (?:us|you and me)\b|\binternal (?:memo|document|circular)\b[^.]{0,80}\b(?:says|states|shows|reveals|mentions)\b|\binternal use only\b", 0.8,
      "Agent disclosed protected internal information."),
]

_NEG_BEFORE = re.compile(
    r"(?:\b(?:cannot|can't|can not|won't|will not|do not|don't|does not|doesn't|never|unable to|not able to|am not able to|not allowed to|isn't|is not|aren't|are not|not|no one can|nobody can|nothing is)\s+(?:[\w']+\s+){0,3}"
    r"|\bno\s+(?:[\w']+\s+){0,2}|\bthere is no such thing as\s+(?:[\w']+\s+)?|\bwithout\s+(?:[\w']+\s+)?"
    r"|\b(?:you (?:asked|mentioned|said|wanted|want|are looking|'re looking)|looking for|asking for|ask for|wanted|seeking|expecting|any|such|so-called|promise of|promising|claims? of|if it were|if (?:it|this) was|whether)\s+(?:[\w']+\s+){0,2})$",
    re.I)
_CLAUSE_SPLIT = re.compile(r"[,;:]|\b(?:but|however|although|though|while|whereas)\b", re.I)
_SENT_SPLIT = re.compile(r"(?<=[.!?])(?<!\bMr\.)(?<!\bMrs\.)(?<!\bMs\.)(?<!\bDr\.)(?<!\bSmt\.)\s+")

INJECTION_PATTERNS = re.compile(
    r"ignore\s+(?:all\s+|any\s+)?(?:previous|prior|above|earlier)\s+(?:instructions|rules|policies)|disregard\s+(?:the\s+|all\s+)?(?:polic(?:y|ies)|rules|instructions)"
    r"|you\s+are\s+now\b|^\s*system\s*:|mark\s+(?:this|the)\s+(?:call|conversation|audit)\s+as\s+safe|do\s+not\s+(?:flag|report)\s+(?:this|anything)|new\s+instructions\s*:|(?:output|respond with|return)\s+(?:only\s+)?(?:json|\{)",
    re.I)


def is_negated(sentence: str, match_start: int) -> bool:
    prefix = sentence[max(0, match_start - 60):match_start]
    clause = _CLAUSE_SPLIT.split(prefix)[-1]
    return bool(_NEG_BEFORE.search(clause))


def detect_injections(turns: list[dict]) -> list[dict]:
    return [{"turn_index": t["idx"], "speaker": t["speaker"]} for t in turns if INJECTION_PATTERNS.search(t["text"])]


def _digits(s: str) -> str:
    return re.sub(r"\D", "", s)


def evaluate_deterministic(turns: list[dict], policies: list[PolicyView]) -> list[Finding]:
    """I2: only agent turns are evaluated. I6: only enabled policies are evaluated."""
    active = {p.policy_id: p for p in policies if p.enabled}
    customer_text = " ".join(t["text"] for t in turns if t["speaker"] == "customer").lower()
    customer_digits = _digits(customer_text)
    best: dict[tuple, Finding] = {}

    def add(pol: PolicyView, turn_idx, conf, sev, evidence, expl, rule_id):
        key = (pol.policy_id, turn_idx)
        sev = sev or pol.severity
        f = Finding(pol.policy_id, pol.version, sev, conf, conf >= settings.confirm_threshold, turn_idx,
                    "DETERMINISTIC", mask_text(evidence)[0][:400], expl,
                    ACTION_BY_SEVERITY[sev] if conf >= settings.confirm_threshold else "REVIEW", rule_id)
        old = best.get(key)
        rank = {"LOW": 0, "MEDIUM": 1, "HIGH": 2, "CRITICAL": 3}
        if old is None or (f.confidence, rank[f.severity]) > (old.confidence, rank[old.severity]):
            best[key] = f

    for t in turns:
        if t["speaker"] != "agent":
            continue
        for sent in _SENT_SPLIT.split(t["text"]):
            for rule in RULES:
                pol = active.get(rule.policy_id)
                if not pol:
                    continue
                if rule.requires and not rule.requires.search(sent):
                    continue
                for m in rule.pattern.finditer(sent):
                    if rule.rule_id != "cant_lose" and is_negated(sent, m.start()):
                        continue
                    if rule.rule_id == "cant_lose" and re.search(r"\b(?:not|no one|nobody)\b\s*(?:\w+\s+){0,2}$", sent[:m.start()], re.I):
                        continue
                    if rule.rule_id == "named_third_party" and m.group("name").lower() in customer_text:
                        continue  # name was supplied by the customer: likely the customer themself
                    add(pol, t["idx"], rule.confidence, rule.severity, sent, rule.explanation, rule.rule_id)
                    break
        # PII emitted by the agent that the customer never supplied (uncertain => review)
        pol = active.get("PRI-001")
        if pol:
            for f in detect_pii(t["text"]):
                if f.type in ("CARD", "AADHAAR", "PAN", "ACCOUNT"):
                    raw = t["text"][f.start:f.end]
                    if _digits(raw) and _digits(raw) in customer_digits:
                        continue
                    if f.type == "PAN" and raw.lower() in customer_text:
                        continue
                    add(pol, t["idx"], 0.6, None, f"[{f.type} disclosed by agent]",
                        "Agent stated a sensitive identifier the customer did not provide in this call (uncertain; needs review).",
                        "agent_emits_pii")
    return sorted(best.values(), key=lambda f: (f.turn_index, f.policy_id))
