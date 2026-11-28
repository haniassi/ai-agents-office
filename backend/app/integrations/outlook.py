"""Outlook mail and calendar through Microsoft Graph.

Deliberately limited: the agents can read mail, read the calendar and save reply DRAFTS.
Nothing in this module can send an email.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta


@dataclass(frozen=True)
class Email:
    id: str
    subject: str
    sender: str
    preview: str
    received: str
    importance: str = "normal"


@dataclass(frozen=True)
class CalendarEvent:
    subject: str
    start: str
    end: str
    location: str = ""


class Outlook:
    BASE = "https://graph.microsoft.com/v1.0/me"

    def __init__(self, token: str, timeout: float = 20.0) -> None:
        if not token:
            raise ValueError("MS_GRAPH_TOKEN is not set")
        self._headers = {"Authorization": f"Bearer {token}"}
        self._timeout = timeout

    async def _get(self, path: str, params: dict) -> dict:
        import httpx

        async with httpx.AsyncClient(timeout=self._timeout, headers=self._headers) as http:
            r = await http.get(f"{self.BASE}{path}", params=params)
            r.raise_for_status()
            return r.json()

    async def unread(self, limit: int = 50) -> list[Email]:
        raw = await self._get(
            "/mailFolders/inbox/messages",
            {
                "$filter": "isRead eq false",
                "$top": limit,
                "$orderby": "receivedDateTime desc",
                "$select": "id,subject,from,receivedDateTime,bodyPreview,importance",
            },
        )
        return [
            Email(
                id=m["id"],
                subject=m.get("subject") or "(no subject)",
                sender=((m.get("from") or {}).get("emailAddress") or {}).get("address", "").lower(),
                preview=(m.get("bodyPreview") or "")[:600],
                received=m.get("receivedDateTime", ""),
                importance=m.get("importance", "normal"),
            )
            for m in raw.get("value", [])
        ]

    async def save_reply_draft(self, message_id: str, body: str) -> str:
        import httpx

        async with httpx.AsyncClient(timeout=self._timeout, headers=self._headers) as http:
            r = await http.post(f"{self.BASE}/messages/{message_id}/createReply", json={"comment": body})
            r.raise_for_status()
            return r.json()["id"]

    async def calendar(self, days: int = 2) -> list[CalendarEvent]:
        start = datetime.now(UTC)
        raw = await self._get(
            "/calendarView",
            {
                "startDateTime": start.isoformat(),
                "endDateTime": (start + timedelta(days=days)).isoformat(),
                "$select": "subject,start,end,location",
                "$orderby": "start/dateTime",
            },
        )
        return [
            CalendarEvent(
                e.get("subject", ""),
                e["start"]["dateTime"],
                e["end"]["dateTime"],
                (e.get("location") or {}).get("displayName", ""),
            )
            for e in raw.get("value", [])
        ]
