"""AI ATC: work email and team tasks.

Three-stage funnel, cheapest first:
1. Rules (free): drop newsletters/no-reply, fast-track VIPs, urgent keywords and high importance.
2. Haiku (cheap): one batched call classifies whatever the rules couldn't decide.
3. Sonnet (smart): only for the emails that need a reply. It drafts replies and extracts tasks.
Drafts are saved to Outlook. Nothing is ever sent.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from ..integrations.outlook import Email, Outlook
from ..llm import Tier
from .base import Agent, Report

NOISE = re.compile(r"no-?reply|newsletter|notifications?@|marketing|unsubscribe|digest", re.I)

CLASSIFY_SYSTEM = (
    "You sort work emails for a busy professional. Mark an email important only if it needs their reply or action."
)
CLASSIFY_SCHEMA = {
    "properties": {"important_ids": {"type": "array", "items": {"type": "string"}}},
    "required": ["important_ids"],
}
DRAFT_SYSTEM = (
    "You are AI ATC, the user's work assistant. For each email write a short, polite reply draft in the sender's "
    "language, and list concrete action items as tasks. Never promise things the user did not agree to."
)
DRAFT_SCHEMA = {
    "properties": {
        "replies": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"email_id": {"type": "string"}, "reply": {"type": "string"}},
                "required": ["email_id", "reply"],
            },
        },
        "tasks": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"title": {"type": "string"}, "owner": {"type": "string"}, "due": {"type": "string"}},
                "required": ["title"],
            },
        },
    },
    "required": ["replies", "tasks"],
}


@dataclass
class Triage:
    important: list[Email] = field(default_factory=list)
    unsure: list[Email] = field(default_factory=list)
    ignored: list[Email] = field(default_factory=list)


def triage(emails: list[Email], vip_senders: list[str], urgent_keywords: list[str]) -> Triage:
    vip = {v.lower() for v in vip_senders}
    vip_domains = {v[1:] for v in vip if v.startswith("@")}
    keywords = [k.lower() for k in urgent_keywords]
    out = Triage()
    for e in emails:
        text = f"{e.subject} {e.preview}".lower()
        domain = e.sender.split("@")[-1]
        if NOISE.search(e.sender) or NOISE.search(e.subject):
            out.ignored.append(e)
        elif e.sender in vip or domain in vip_domains or e.importance == "high" or any(k in text for k in keywords):
            out.important.append(e)
        else:
            out.unsure.append(e)
    return out


def _fmt(emails: list[Email]) -> str:
    return "\n\n".join(f"[{e.id}] From: {e.sender}\nSubject: {e.subject}\n{e.preview}" for e in emails)


class ATC(Agent):
    id, name, tier = "atc", "AI ATC", Tier.SMART
    avoided_call_tokens = (700, 0)  # per email we didn't have to show the model

    def __init__(
        self, *, outlook: Outlook | None, stores, vip_senders: list[str], urgent_keywords: list[str], **kw
    ) -> None:
        super().__init__(**kw)
        self.outlook = outlook
        self.stores = stores
        self.vip = vip_senders
        self.keywords = urgent_keywords

    async def check(self) -> Report | None:
        if not self.outlook:
            self.solved_by_code("Outlook not configured", avoided_calls=0)
            return None

        seen: dict = self.stores.seen.read()
        emails = [e for e in await self.outlook.unread() if e.id not in seen.get("emails", [])]
        if not emails:
            self.solved_by_code("No new email", avoided_calls=0)
            return None

        t = triage(emails, self.vip, self.keywords)
        if t.ignored:
            self.solved_by_code(f"Filtered {len(t.ignored)} of {len(emails)} emails", avoided_calls=len(t.ignored))

        important = list(t.important)
        if t.unsure:
            res = await self.llm.extract(
                agent=self.id,
                tier=Tier.FAST,
                system=CLASSIFY_SYSTEM,
                name="classify",
                schema=CLASSIFY_SCHEMA,
                prompt=_fmt(t.unsure),
                label=f"Sorting {len(t.unsure)} emails",
                max_tokens=300,
            )
            ids = set((res.data or {}).get("important_ids", []))
            important += [e for e in t.unsure if e.id in ids]

        drafts, new_tasks = 0, []
        if important:
            res = await self.llm.extract(
                agent=self.id,
                tier=Tier.SMART,
                system=DRAFT_SYSTEM,
                name="drafts",
                schema=DRAFT_SCHEMA,
                prompt=_fmt(important),
                label=f"Drafting {len(important)} replies",
                max_tokens=1500,
            )
            data = res.data or {"replies": [], "tasks": []}
            for r in data["replies"]:
                await self.outlook.save_reply_draft(r["email_id"], r["reply"])
                drafts += 1
            for task in data["tasks"]:
                new_tasks.append(
                    self.stores.tasks.add(task["title"], task.get("owner", "me"), task.get("due", ""), "email")
                )

        seen["emails"] = (seen.get("emails", []) + [e.id for e in emails])[-2000:]
        self.stores.seen.write(seen)

        open_tasks = len(self.stores.tasks.open_tasks())
        summary = (
            f"{len(emails)} new emails · {len(important)} need you · "
            f"{drafts} drafts saved · {open_tasks} open team tasks"
        )
        return Report(self.id, summary, {"drafts": drafts, "new_tasks": new_tasks}, urgent=bool(important))
