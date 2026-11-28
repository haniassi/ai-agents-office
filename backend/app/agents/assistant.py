"""AI Assistant: daily life. Calendar and reminders are code; Haiku writes a short plan only when the agenda changed."""

from __future__ import annotations

import hashlib
import json
from datetime import date, timedelta

from ..integrations.outlook import Outlook
from ..llm import Tier
from .base import Agent, Report

SYSTEM = "You are AI Assistant. Turn the agenda into a short, practical plan for tomorrow: max 5 bullets, times first."


def due_reminders(reminders: list[dict], until: date) -> list[dict]:
    return sorted(
        (r for r in reminders if r.get("when", "9999") <= until.isoformat() + "T23:59"), key=lambda r: r["when"]
    )


class Assistant(Agent):
    id, name, tier = "asst", "AI Assistant", Tier.FAST
    avoided_call_tokens = (1200, 300)

    def __init__(self, *, outlook: Outlook | None, stores, **kw) -> None:
        super().__init__(**kw)
        self.outlook = outlook
        self.stores = stores

    async def check(self) -> Report | None:
        events = await self.outlook.calendar(days=2) if self.outlook else []
        reminders = due_reminders(self.stores.reminders.read(), date.today() + timedelta(days=1))
        agenda = {"events": [e.__dict__ for e in events], "reminders": reminders}
        digest = hashlib.sha256(json.dumps(agenda, sort_keys=True).encode()).hexdigest()

        seen: dict = self.stores.seen.read()
        if seen.get("agenda") == digest or not (events or reminders):
            self.solved_by_code(f"Agenda unchanged · {len(events)} events, {len(reminders)} reminders")
            return Report(self.id, f"{len(events)} events, {len(reminders)} reminders", agenda)

        res = await self.llm.ask(
            agent=self.id,
            tier=self.tier,
            system=SYSTEM,
            max_tokens=300,
            label="Planning tomorrow",
            prompt=json.dumps(agenda, ensure_ascii=False),
        )
        seen["agenda"] = digest
        self.stores.seen.write(seen)
        return Report(self.id, res.text, agenda)
