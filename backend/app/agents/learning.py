"""AI Learning: MSc (University of Leeds) plus the NVIDIA and Johns Hopkins courses.

Deadlines and progress are code. Claude (Haiku) only summarises notes that are new or changed,
tracked by a content hash so an unchanged file is never summarised twice.
"""

from __future__ import annotations

import hashlib
from datetime import date, timedelta
from pathlib import Path

from ..llm import Tier
from .base import Agent, Report

SYSTEM = (
    "You are AI Learning, a study coach for an MSc in Artificial Intelligence student. "
    "Summarise the notes into 5 bullet points of key ideas, then 3 quick self-test questions."
)


def upcoming(deadlines: list[dict], days: int, today: date | None = None) -> list[dict]:
    today = today or date.today()
    end = today + timedelta(days=days)
    soon = [d for d in deadlines if today.isoformat() <= d["due"] <= end.isoformat()]
    return sorted(soon, key=lambda d: d["due"])


def changed_notes(notes_dir: Path, known: dict[str, str]) -> list[tuple[Path, str]]:
    out = []
    for p in sorted(notes_dir.glob("*")):
        if p.suffix.lower() not in {".md", ".txt"} or p.name.lower() == "readme.md":
            continue
        digest = hashlib.sha256(p.read_bytes()).hexdigest()
        if known.get(p.name) != digest:
            out.append((p, digest))
    return out


class Learning(Agent):
    id, name, tier = "learn", "AI Learning", Tier.FAST
    avoided_call_tokens = (3000, 500)

    def __init__(self, *, stores, horizon_days: int = 14, **kw) -> None:
        super().__init__(**kw)
        self.stores = stores
        self.horizon = horizon_days

    async def check(self) -> Report | None:
        soon = upcoming(self.stores.deadlines.read(), self.horizon)
        courses = self.stores.courses.read()
        self.solved_by_code(f"Deadline check: {len(soon)} due in {self.horizon} days")

        seen: dict = self.stores.seen.read()
        known = seen.get("notes", {})
        summaries = []
        for path, digest in changed_notes(self.stores.notes_dir, known):
            res = await self.llm.ask(
                agent=self.id,
                tier=self.tier,
                system=SYSTEM,
                max_tokens=700,
                label=f"Summarising {path.stem}",
                prompt=path.read_text(errors="ignore")[:40_000],
            )
            summaries.append({"file": path.name, "summary": res.text})
            known[path.name] = digest
        seen["notes"] = known
        self.stores.seen.write(seen)

        lines = [f"{d['due']}: {d['title']}" for d in soon[:5]]
        progress = ", ".join(f"{c['course']} {c.get('progress_pct', 0)}%" for c in courses)
        summary = (
            f"{len(soon)} deadlines soon"
            + (f" (next: {lines[0]})" if lines else "")
            + (f" · {progress}" if progress else "")
        )
        if summaries:
            summary += f" · {len(summaries)} new note summaries"
        return Report(
            self.id,
            summary,
            {"deadlines": soon, "summaries": summaries},
            urgent=any(d["due"] <= (date.today() + timedelta(days=2)).isoformat() for d in soon),
        )
