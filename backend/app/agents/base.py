"""Shared agent behaviour: code-first work loop, reporting, and idle/break state for the office."""

from __future__ import annotations

import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

from ..events import EventBus, Kind
from ..ledger import CostLedger
from ..llm import LLMClient, Tier


@dataclass
class Report:
    agent: str
    summary: str
    data: dict[str, Any] = field(default_factory=dict)
    ts: float = field(default_factory=time.time)
    urgent: bool = False


class Agent(ABC):
    id: str = ""
    name: str = ""
    tier: Tier = Tier.FAST
    #: Rough size of the LLM call this agent avoids when code handles a check. Used for the savings counter.
    avoided_call_tokens: tuple[int, int] = (1500, 300)

    def __init__(self, *, llm: LLMClient, bus: EventBus, ledger: CostLedger) -> None:
        self.llm = llm
        self.bus = bus
        self.ledger = ledger
        self.last_report: Report | None = None
        self.last_active = time.time()
        self.on_break = False

    # ---- lifecycle -------------------------------------------------------------
    async def run_once(self) -> Report | None:
        """One scheduled check. Subclasses implement `check()`; this wrapper handles state and errors."""
        self._wake()
        try:
            report = await self.check()
        except Exception as exc:
            self.bus.emit(self.id, Kind.ERROR, f"{type(exc).__name__}: {exc}")
            return None
        finally:
            self.last_active = time.time()
        if report:
            self.last_report = report
        return report

    @abstractmethod
    async def check(self) -> Report | None:
        """Do the work. Prefer plain code; call `self.llm` only for judgement or writing."""

    # ---- helpers for subclasses ------------------------------------------------
    def solved_by_code(self, text: str, *, avoided_calls: int = 1) -> None:
        """Record a task that needed no LLM, and how much that saved."""
        i, o = self.avoided_call_tokens
        saved = self.llm.estimate(self.tier, i, o) * avoided_calls
        self.ledger.record_code(self.id, saved)
        self.bus.emit(self.id, Kind.CODE, text, saved=saved)

    def say(self, text: str, to: str = "") -> None:
        self.bus.emit(self.id, Kind.SAY, text, data={"to": to} if to else {})

    # ---- breaks (purely visual: the office walks idle agents to the lounge) ----
    def maybe_take_break(self, idle_s: int) -> None:
        if not self.on_break and time.time() - self.last_active > idle_s:
            self.on_break = True
            self.bus.emit(self.id, Kind.BREAK, "Coffee break")

    def _wake(self) -> None:
        if self.on_break:
            self.on_break = False
            self.bus.emit(self.id, Kind.BACK, "Back to desk")
