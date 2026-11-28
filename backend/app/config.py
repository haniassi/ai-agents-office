"""Runtime configuration, read once from environment variables (and an optional .env file)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

try:  # optional: python-dotenv
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:  # pragma: no cover
    pass


def _env(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()


def _env_list(name: str, default: str = "") -> list[str]:
    return [item.strip() for item in _env(name, default).split(",") if item.strip()]


def _env_float(name: str, default: float) -> float:
    try:
        return float(_env(name, str(default)))
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    # --- Claude ---
    anthropic_api_key: str = field(default_factory=lambda: _env("ANTHROPIC_API_KEY"))
    model_smart: str = field(default_factory=lambda: _env("MODEL_SMART", "claude-sonnet-5-5"))
    model_fast: str = field(default_factory=lambda: _env("MODEL_FAST", "claude-haiku-5-5"))
    response_cache_ttl_s: int = field(default_factory=lambda: int(_env_float("RESPONSE_CACHE_TTL_S", 6 * 3600)))
    monthly_budget_usd: float = field(default_factory=lambda: _env_float("MONTHLY_BUDGET_USD", 10.0))

    # --- AI Investor ---
    finnhub_api_key: str = field(default_factory=lambda: _env("FINNHUB_API_KEY"))
    watchlist: list[str] = field(default_factory=lambda: _env_list("WATCHLIST", "GLD,NVDA,ANT"))
    alert_threshold_pct: float = field(default_factory=lambda: _env_float("ALERT_THRESHOLD_PCT", 3.0))

    # --- AI ATC / AI Assistant (Microsoft Graph) ---
    ms_graph_token: str = field(default_factory=lambda: _env("MS_GRAPH_TOKEN"))
    vip_senders: list[str] = field(default_factory=lambda: _env_list("VIP_SENDERS"))
    urgent_keywords: list[str] = field(
        default_factory=lambda: _env_list("URGENT_KEYWORDS", "urgent,asap,deadline,approval,action required,today")
    )

    # --- Schedule (seconds) ---
    interval_investor_s: int = field(default_factory=lambda: int(_env_float("INTERVAL_INVESTOR_S", 900)))
    interval_atc_s: int = field(default_factory=lambda: int(_env_float("INTERVAL_ATC_S", 600)))
    interval_learning_s: int = field(default_factory=lambda: int(_env_float("INTERVAL_LEARNING_S", 3600)))
    interval_assistant_s: int = field(default_factory=lambda: int(_env_float("INTERVAL_ASSISTANT_S", 3600)))
    brief_time: str = field(default_factory=lambda: _env("BRIEF_TIME", "18:00"))  # local HH:MM
    idle_break_s: int = field(default_factory=lambda: int(_env_float("IDLE_BREAK_S", 300)))

    # --- Paths ---
    data_dir: Path = field(
        default_factory=lambda: Path(_env("DATA_DIR", str(Path(__file__).resolve().parent.parent / "data")))
    )

    @property
    def has_claude(self) -> bool:
        return bool(self.anthropic_api_key)


settings = Settings()
