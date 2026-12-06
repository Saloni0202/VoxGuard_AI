"""Lightweight offline TF-IDF policy retrieval (pure Python, deterministic)."""
import math
import re
from collections import Counter

from .policy_engine import PolicyView

_TOK = re.compile(r"[a-z0-9]+")
_STOP = set("a an the and or of to in on for is are was were be been it this that with as by at from you your we our i".split())


def tokenize(text: str) -> list[str]:
    return [w for w in _TOK.findall(text.lower()) if w not in _STOP and len(w) > 1]


class PolicyRetriever:
    def __init__(self, policies: list[PolicyView]):
        self.passages = []  # (policy, text)
        for p in policies:
            if not p.enabled:  # I6
                continue
            self.passages.append((p, f"{p.name}. {p.description}"))
            for c in p.criteria:
                self.passages.append((p, c))
        docs = [Counter(tokenize(t)) for _, t in self.passages]
        n = max(len(docs), 1)
        df = Counter(w for d in docs for w in d)
        self.idf = {w: math.log((1 + n) / (1 + c)) + 1.0 for w, c in df.items()}
        self.vecs = [self._vec(d) for d in docs]

    def _vec(self, counts: Counter) -> dict:
        v = {w: (1 + math.log(c)) * self.idf.get(w, 0.0) for w, c in counts.items() if w in self.idf}
        norm = math.sqrt(sum(x * x for x in v.values())) or 1.0
        return {w: x / norm for w, x in v.items()}

    def retrieve(self, query: str, top_k: int = 3) -> list[dict]:
        q = self._vec(Counter(tokenize(query)))
        best: dict[str, dict] = {}
        for (pol, text), vec in zip(self.passages, self.vecs):
            score = sum(q.get(w, 0.0) * x for w, x in vec.items())
            if score > 0 and (pol.policy_id not in best or score > best[pol.policy_id]["similarity"]):
                best[pol.policy_id] = {"policy_id": pol.policy_id, "version": pol.version, "name": pol.name,
                                       "passage": text, "similarity": round(score, 4)}
        return sorted(best.values(), key=lambda r: -r["similarity"])[:top_k]
