"""Environment-based configuration."""
import os
from dataclasses import dataclass, field


def _f(name: str, default: str) -> str:
    return os.environ.get(name, default)


@dataclass(frozen=True)
class Settings:
    database_url: str = field(default_factory=lambda: _f("DATABASE_URL", "sqlite:///./voxguard.db"))
    queue_mode: str = field(default_factory=lambda: _f("QUEUE_MODE", "thread"))
    worker_threads: int = field(default_factory=lambda: int(_f("WORKER_THREADS", "4")))
    max_attempts: int = field(default_factory=lambda: int(_f("MAX_ATTEMPTS", "3")))
    llm_provider: str = field(default_factory=lambda: _f("LLM_PROVIDER", "none").lower())
    llm_api_key: str = field(default_factory=lambda: _f("LLM_API_KEY", ""))
    llm_model: str = field(default_factory=lambda: _f("LLM_MODEL", "gpt-4o-mini"))
    llm_base_url: str = field(default_factory=lambda: _f("LLM_BASE_URL", "https://api.openai.com/v1"))
    llm_timeout: float = field(default_factory=lambda: float(_f("LLM_TIMEOUT_SECONDS", "15")))
    log_level: str = field(default_factory=lambda: _f("LOG_LEVEL", "INFO"))
    # Transparent, configurable severity weights (see README "Risk scoring").
    severity_weights: dict = field(default_factory=lambda: {"LOW": 20, "MEDIUM": 40, "HIGH": 70, "CRITICAL": 100})
    confirm_threshold: float = 0.8   # deterministic confidence >= this => confirmed
    llm_min_confidence: float = 0.7  # LLM-only findings below this => REVIEW_REQUIRED
    max_turns: int = 500
    max_turn_chars: int = 5000
    max_batch: int = 1000


settings = Settings()
