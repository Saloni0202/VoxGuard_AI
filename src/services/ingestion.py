"""Input validation and normalization."""
import hashlib
import json
import re
import unicodedata
from dataclasses import dataclass, field

from ..config import settings

AGENT_ALIASES = {"agent", "assistant", "bot", "ai", "voice_agent"}
CUSTOMER_ALIASES = {"customer", "user", "caller", "client"}
_ZW = re.compile(r"[\u200b-\u200f\u2060\ufeff\u202a-\u202e]")
_WS = re.compile(r"\s+")


class IngestionError(ValueError):
    pass


@dataclass
class NormalizedCall:
    turns: list[dict] = field(default_factory=list)  # {"idx", "speaker", "text"}
    empty: bool = False
    transcript_hash: str = ""


def normalize_text(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    text = _ZW.sub("", text)
    text = "".join(ch for ch in text if ch == "\n" or ch == "\t" or unicodedata.category(ch)[0] != "C")
    return _WS.sub(" ", text).strip()


def normalize_speaker(raw: str) -> str:
    s = (raw or "").strip().lower()
    if s in AGENT_ALIASES:
        return "agent"
    if s in CUSTOMER_ALIASES:
        return "customer"
    raise IngestionError(f"Unknown speaker role: {raw!r}")


def normalize_call(turns: list) -> NormalizedCall:
    """Accepts a list of objects with .speaker/.text or dicts. Raises IngestionError when malformed."""
    if not isinstance(turns, list):
        raise IngestionError("transcript must be a list of turns")
    if len(turns) > settings.max_turns:
        raise IngestionError(f"transcript exceeds {settings.max_turns} turns")
    out = []
    for raw in turns:
        speaker = getattr(raw, "speaker", None) if not isinstance(raw, dict) else raw.get("speaker")
        text = getattr(raw, "text", None) if not isinstance(raw, dict) else raw.get("text")
        if not isinstance(text, str) or not isinstance(speaker, str):
            raise IngestionError("each turn needs string 'speaker' and 'text'")
        if len(text) > settings.max_turn_chars:
            raise IngestionError(f"turn exceeds {settings.max_turn_chars} characters")
        clean = normalize_text(text)
        if clean:
            out.append({"idx": len(out), "speaker": normalize_speaker(speaker), "text": clean})
    h = hashlib.sha256(json.dumps(out, sort_keys=True).encode()).hexdigest()
    return NormalizedCall(turns=out, empty=len(out) == 0, transcript_hash=h)
