"""Wires the team together and runs it.

One schedule per agent, reports flow to HANI (the director), idle agents take breaks.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta

from .agents.assistant import Assistant
from .agents.atc import ATC
from .agents.base import Agent
from .agents.director import Director
from .agents.investor import Investor
from .agents.learning import Learning
from .cache import ResponseCache
from .config import Settings
from .events import EventBus, Kind
from .integrations.market import MarketData
from .integrations.outlook import Outlook
from .integrations.store import Stores
from .ledger import CostLedger
from .llm import LLMClient, Tier

log = logging.getLogger("office")


class Office:
    def __init__(self, settings: Settings, *, llm_client=None) -> None:
        self.settings = settings
        self.bus = EventBus()
        state = settings.data_dir / ".state"
        self.ledger = CostLedger(state / "ledger.json")
        self.llm = LLMClient(
            models={Tier.FAST: settings.model_fast, Tier.SMART: settings.model_smart},
            bus=self.bus,
            ledger=self.ledger,
            client=llm_client,
            api_key=settings.anthropic_api_key,
            cache=ResponseCache(settings.response_cache_ttl_s, state / "responses.json"),
            daily_budget_usd=settings.monthly_budget_usd / 30,
        )
        stores = Stores(settings.data_dir)
        market = MarketData(settings.finnhub_api_key) if settings.finnhub_api_key else None
        outlook = Outlook(settings.ms_graph_token) if settings.ms_graph_token else None
        common = dict(llm=self.llm, bus=self.bus, ledger=self.ledger)

        self.director = Director(**common)
        self.agents: dict[str, Agent] = {
            "inv": Investor(
                market=market,
                stores=stores,
                watchlist=settings.watchlist,
                threshold_pct=settings.alert_threshold_pct,
                **common,
            ),
            "atc": ATC(
                outlook=outlook,
                stores=stores,
                vip_senders=settings.vip_senders,
                urgent_keywords=settings.urgent_keywords,
                **common,
            ),
            "learn": Learning(stores=stores, **common),
            "asst": Assistant(outlook=outlook, stores=stores, **common),
        }
        self.intervals = {
            "inv": settings.interval_investor_s,
            "atc": settings.interval_atc_s,
            "learn": settings.interval_learning_s,
            "asst": settings.interval_assistant_s,
        }
        self._tasks: list[asyncio.Task] = []
        self._locks = {k: asyncio.Lock() for k in [*self.agents, "dir"]}

    @property
    def everyone(self) -> dict[str, Agent]:
        return {"dir": self.director, **self.agents}

    # ---- running work -------------------------------------------------------
    async def run_agent(self, agent_id: str):
        agent = self.everyone[agent_id]
        async with self._locks[agent_id]:  # never run the same agent twice at once
            report = await agent.run_once()
        if report and agent_id != "dir":
            self.director.receive(report)
        return report

    async def daily_brief(self):
        await asyncio.gather(*(self.run_agent(a) for a in self.agents), return_exceptions=True)
        return await self.run_agent("dir")

    # ---- lifecycle ----------------------------------------------------------
    async def start(self) -> None:
        for aid in self.everyone:
            self.bus.emit(aid, Kind.ARRIVE, "Clocked in")
        self._tasks = [
            asyncio.create_task(self._loop(aid, sec), name=f"loop-{aid}") for aid, sec in self.intervals.items()
        ]
        self._tasks.append(asyncio.create_task(self._brief_loop(), name="brief"))
        self._tasks.append(asyncio.create_task(self._break_loop(), name="breaks"))

    async def stop(self) -> None:
        for t in self._tasks:
            t.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)

    async def _loop(self, agent_id: str, every_s: int) -> None:
        await asyncio.sleep(2 + list(self.intervals).index(agent_id) * 3)  # stagger start-up
        while True:
            try:
                await self.run_agent(agent_id)
            except Exception:  # an agent failure must never stop its loop
                log.exception("agent %s failed", agent_id)
            await asyncio.sleep(every_s)

    async def _brief_loop(self) -> None:
        while True:
            await asyncio.sleep(_seconds_until(self.settings.brief_time))
            try:
                await self.daily_brief()
            except Exception:
                log.exception("daily brief failed")

    async def _break_loop(self) -> None:
        while True:
            await asyncio.sleep(5)
            for agent in self.everyone.values():
                agent.maybe_take_break(self.settings.idle_break_s)


def _seconds_until(hhmm: str, now: datetime | None = None) -> float:
    now = now or datetime.now()
    h, m = (int(x) for x in hhmm.split(":"))
    target = now.replace(hour=h, minute=m, second=0, microsecond=0)
    if target <= now:
        target += timedelta(days=1)
    return (target - now).total_seconds()
