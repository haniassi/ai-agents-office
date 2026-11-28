"""AI Investor: watches gold, NVDA and ANT.

Prices and P/L are pure code; Claude is called only when a move crosses the alert threshold.
"""

from __future__ import annotations

from dataclasses import dataclass

from ..events import Kind
from ..integrations.market import MarketData, Quote
from ..llm import Tier
from .base import Agent, Report

SYSTEM = (
    "You are AI Investor, a read-only portfolio analyst for one person. "
    "You never trade and never tell the user to buy or sell. "
    "Given a price move and recent headlines, explain in at most 4 short bullet points what likely drove it "
    "and what to watch next. Say clearly when the headlines don't explain the move."
)


@dataclass(frozen=True)
class Position:
    symbol: str
    label: str
    quantity: float
    buy_price: float
    price: float

    @property
    def value(self) -> float:
        return self.quantity * self.price

    @property
    def pnl(self) -> float:
        return self.quantity * (self.price - self.buy_price)

    @property
    def pnl_pct(self) -> float:
        return 0.0 if not self.buy_price else (self.price / self.buy_price - 1) * 100


def build_positions(holdings: list[dict], quotes: list[Quote]) -> list[Position]:
    by_symbol = {q.symbol: q for q in quotes}
    return [
        Position(
            h["symbol"],
            h.get("label", h["symbol"]),
            float(h.get("quantity", 0)),
            float(h.get("buy_price", 0)),
            by_symbol[h["symbol"]].price,
        )
        for h in holdings
        if h["symbol"] in by_symbol
    ]


def find_alerts(quotes: list[Quote], threshold_pct: float) -> list[Quote]:
    return [q for q in quotes if abs(q.change_pct) >= threshold_pct]


class Investor(Agent):
    id, name, tier = "inv", "AI Investor", Tier.SMART
    avoided_call_tokens = (2500, 400)

    def __init__(self, *, market: MarketData | None, stores, watchlist: list[str], threshold_pct: float, **kw) -> None:
        super().__init__(**kw)
        self.market = market
        self.stores = stores
        self.watchlist = watchlist
        self.threshold = threshold_pct

    async def check(self) -> Report | None:
        if not self.market:
            self.solved_by_code("Market data not configured", avoided_calls=0)
            return None

        quotes = await self.market.quotes(self.watchlist)
        positions = build_positions(self.stores.portfolio.read(), quotes)
        total_pnl = sum(p.pnl for p in positions)
        alerts = find_alerts(quotes, self.threshold)
        moves = ", ".join(f"{q.symbol} {q.change_pct:+.1f}%" for q in quotes)

        if not alerts:
            self.solved_by_code(f"No move over {self.threshold:g}% · {moves}")
            return Report(
                self.id, f"Quiet day: {moves}. P/L {total_pnl:+,.2f}", {"quotes": [q.__dict__ for q in quotes]}
            )

        self.bus.emit(self.id, Kind.ALERT, ", ".join(f"{q.symbol} {q.change_pct:+.1f}%" for q in alerts))
        lines = []
        for q in alerts:
            news = await self.market.news(q.symbol)
            headlines = "\n".join(f"- {n['headline']} ({n['source']})" for n in news) or "- no headlines found"
            result = await self.llm.ask(
                agent=self.id,
                tier=self.tier,
                system=SYSTEM,
                max_tokens=400,
                label=f"Analysing the {q.symbol} move",
                prompt=f"{q.symbol} moved {q.change_pct:+.2f}% today "
                f"(price {q.price}, previous close {q.prev_close}).\n"
                f"Recent headlines:\n{headlines}",
            )
            lines.append(f"{q.symbol} {q.change_pct:+.1f}%: {result.text}")
        return Report(self.id, "\n".join(lines), {"alerts": [q.symbol for q in alerts]}, urgent=True)
