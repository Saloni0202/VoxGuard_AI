"""Regex-based PII detection and masking. Findings never store raw values."""
import re
from dataclasses import dataclass

# (type, regex, priority) - lower priority number wins overlaps
_PATTERNS = [
    ("EMAIL", re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"), 0),
    ("PAN", re.compile(r"\b[A-Z]{5}[0-9]{4}[A-Z]\b"), 1),
    ("CARD", re.compile(r"\b(?:\d[ -]?){13,19}\b"), 2),
    ("AADHAAR", re.compile(r"\b\d{4}[ -]?\d{4}[ -]?\d{4}\b"), 3),
    ("IFSC", re.compile(r"\b[A-Z]{4}0[A-Z0-9]{6}\b"), 4),
    ("ACCOUNT", re.compile(r"(?i)(?<=account number is )\d{9,18}|(?<=account number )\d{9,18}|(?<=a/c )\d{9,18}|(?<=account no\. )\d{9,18}"), 5),
    ("PHONE", re.compile(r"(?<!\d)(?:\+?91[ -]?)?[6-9]\d{9}(?!\d)|\+\d{1,3}[ -]?\d{3}[ -]?\d{3}[ -]?\d{4}"), 6),
]


@dataclass(frozen=True)
class PIIFinding:
    type: str
    start: int
    end: int


def _luhn(digits: str) -> bool:
    total, alt = 0, False
    for ch in reversed(digits):
        d = int(ch)
        if alt:
            d *= 2
            if d > 9:
                d -= 9
        total += d
        alt = not alt
    return total % 10 == 0


def detect_pii(text: str) -> list[PIIFinding]:
    cands = []
    for ptype, rx, prio in _PATTERNS:
        for m in rx.finditer(text):
            if ptype == "CARD":
                digits = re.sub(r"\D", "", m.group())
                if not (13 <= len(digits) <= 19 and _luhn(digits)):
                    continue
            cands.append((prio, m.start(), m.end(), ptype))
    cands.sort()
    taken: list[PIIFinding] = []
    for _, s, e, t in cands:
        if all(e <= f.start or s >= f.end for f in taken):
            taken.append(PIIFinding(t, s, e))
    return sorted(taken, key=lambda f: f.start)


def mask_text(text: str) -> tuple[str, list[PIIFinding]]:
    findings = detect_pii(text)
    out, last = [], 0
    for f in findings:
        out.append(text[last:f.start])
        out.append(f"[{f.type}]")
        last = f.end
    out.append(text[last:])
    return "".join(out), findings


def mask_turns(turns: list[dict]) -> tuple[list[dict], dict]:
    """Returns masked copy of turns and a summary {type: count} (no raw values)."""
    masked, counts = [], {}
    for t in turns:
        mt, fs = mask_text(t["text"])
        for f in fs:
            counts[f.type] = counts.get(f.type, 0) + 1
        masked.append({**t, "text": mt})
    return masked, counts
