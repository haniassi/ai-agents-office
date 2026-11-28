"""Per-agent spend and savings, persisted to disk so the numbers survive restarts."""

from __future__ import annotations

import json
import threading
from dataclasses import asdict, dataclass, field
from datetime import date
from pathlib import Path

from .pricing import Usage


@dataclass
class AgentTotals:
    spent: float = 0.0
    saved: float = 0.0
    llm_calls: int = 0
    code_tasks: int = 0
    cache_hits: int = 0
    tokens: int = 0


@dataclass
class DayLedger:
    day: str = field(default_factory=lambda: date.today().isoformat())
    agents: dict[str, AgentTotals] = field(default_factory=dict)


class CostLedger:
    def __init__(self, path: Path | None = None) -> None:
        self._path = path
        self._lock = threading.Lock()
        self._today = self._load()

    # --- recording ---
    def record_llm(self, agent: str, cost: float, usage: Usage) -> None:
        with self._lock:
            t = self._totals(agent)
            t.spent += cost
            t.llm_calls += 1
            t.tokens += usage.total
            self._save()

    def record_code(self, agent: str, saved: float) -> None:
        with self._lock:
            t = self._totals(agent)
            t.saved += saved
            t.code_tasks += 1
            self._save()

    def record_cache_hit(self, agent: str, saved: float) -> None:
        with self._lock:
            t = self._totals(agent)
            t.saved += saved
            t.cache_hits += 1
            self._save()

    # --- reading ---
    def snapshot(self) -> dict:
        with self._lock:
            self._roll_day()
            agents = {k: asdict(v) for k, v in self._today.agents.items()}
        spent = sum(a["spent"] for a in agents.values())
        saved = sum(a["saved"] for a in agents.values())
        code = sum(a["code_tasks"] + a["cache_hits"] for a in agents.values())
        llm = sum(a["llm_calls"] for a in agents.values())
        return {
            "day": self._today.day,
            "spent": round(spent, 6),
            "saved": round(saved, 6),
            "code_share": round(code / (code + llm), 3) if code + llm else 0.0,
            "agents": agents,
        }

    # --- internals ---
    def _totals(self, agent: str) -> AgentTotals:
        self._roll_day()
        return self._today.agents.setdefault(agent, AgentTotals())

    def _roll_day(self) -> None:
        if self._today.day != date.today().isoformat():
            self._today = DayLedger()

    def _load(self) -> DayLedger:
        if self._path and self._path.exists():
            raw = json.loads(self._path.read_text())
            if raw.get("day") == date.today().isoformat():
                return DayLedger(raw["day"], {k: AgentTotals(**v) for k, v in raw.get("agents", {}).items()})
        return DayLedger()

    def _save(self) -> None:
        if not self._path:
            return
        self._path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"day": self._today.day, "agents": {k: asdict(v) for k, v in self._today.agents.items()}}
        tmp = self._path.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, indent=2))
        tmp.replace(self._path)
