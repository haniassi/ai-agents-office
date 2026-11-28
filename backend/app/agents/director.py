"""HANI (the director): receives every report, reacts to urgent ones, and writes the daily brief."""

from __future__ import annotations

import time

from ..events import Kind
from ..llm import Tier, plain
from .base import Agent, Report

SYSTEM = (
    "You are HANI, the director of a personal AI team. Combine your team's reports into ONE brief: "
    "first the top 3 priorities, then one line per area (Investor, ATC, Learning, Assistant). No filler, no greetings."
)


class Director(Agent):
    id, name, tier = "dir", "HANI", Tier.SMART
    avoided_call_tokens = (2500, 500)

    def __init__(self, **kw) -> None:
        super().__init__(**kw)
        self.inbox: dict[str, Report] = {}
        self.last_brief_at = 0.0
        self.last_brief = ""

    def receive(self, report: Report) -> None:
        self.inbox[report.agent] = report
        if report.urgent:
            headline = plain(report.summary.splitlines()[0]).split(":")[0].strip()
            self.say(f"Noted: {headline[:40]}", to=report.agent)

    async def check(self) -> Report | None:
        """The daily brief. Skips the LLM entirely if nothing changed since the last brief."""
        fresh = [r for r in self.inbox.values() if r.ts > self.last_brief_at]
        if not fresh:
            self.solved_by_code("Nothing new since the last brief")
            return None

        body = "\n\n".join(f"## {r.agent}\n{r.summary}" for r in self.inbox.values())
        res = await self.llm.ask(
            agent=self.id,
            tier=self.tier,
            system=SYSTEM,
            prompt=body,
            max_tokens=600,
            label="Writing the daily brief",
            use_cache=False,
        )
        self.last_brief_at, self.last_brief = time.time(), res.text
        self.bus.emit(self.id, Kind.BRIEF, "Daily brief ready", data={"brief": res.text})
        return Report(self.id, res.text)
