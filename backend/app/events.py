"""Typed events and an in-process pub/sub bus that streams them to the 3D office."""
from __future__ import annotations

import asyncio
import time
from collections import deque
from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any


class Kind(str, Enum):
    ARRIVE = "arrive"        # agent clocks in
    CODE = "code"            # task solved by plain code, no LLM call
    LLM_START = "llm_start"  # agent started an LLM call
    LLM_DONE = "llm_done"    # LLM call finished (carries cost)
    BREAK = "break"          # idle: walks to the lounge
    BACK = "back"            # returns to the desk
    SAY = "say"              # one agent talks to another
    ALERT = "alert"          # something needs attention
    BRIEF = "brief"          # HANI (the director) published a brief
    ERROR = "error"


@dataclass(frozen=True)
class Event:
    agent: str
    kind: Kind
    text: str
    model: str = ""
    cost: float = 0.0
    saved: float = 0.0
    data: dict[str, Any] = field(default_factory=dict)
    ts: float = field(default_factory=time.time)

    def to_json(self) -> dict[str, Any]:
        out = asdict(self)
        out["kind"] = self.kind.value
        return out


class EventBus:
    """Fan-out bus. Each subscriber gets its own bounded queue, so a slow browser tab never blocks the agents."""

    def __init__(self, history: int = 200, queue_size: int = 500) -> None:
        self._history: deque[Event] = deque(maxlen=history)
        self._subscribers: set[asyncio.Queue[Event]] = set()
        self._queue_size = queue_size

    @property
    def history(self) -> list[Event]:
        return list(self._history)

    def subscribe(self) -> asyncio.Queue[Event]:
        q: asyncio.Queue[Event] = asyncio.Queue(maxsize=self._queue_size)
        self._subscribers.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue[Event]) -> None:
        self._subscribers.discard(q)

    def publish(self, event: Event) -> None:
        self._history.append(event)
        for q in list(self._subscribers):
            if q.full():  # drop the oldest event for this slow subscriber
                q.get_nowait()
            q.put_nowait(event)

    def emit(self, agent: str, kind: Kind, text: str, **kw: Any) -> Event:
        event = Event(agent=agent, kind=kind, text=text, **kw)
        self.publish(event)
        return event
