"""Market data from Finnhub (https://finnhub.io). Read-only by design: there is no trading code in this project."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta


@dataclass(frozen=True)
class Quote:
    symbol: str
    price: float
    change_pct: float
    prev_close: float


class MarketData:
    BASE = "https://finnhub.io/api/v1"

    def __init__(self, api_key: str, timeout: float = 15.0) -> None:
        if not api_key:
            raise ValueError("FINNHUB_API_KEY is not set")
        self._key = api_key
        self._timeout = timeout

    async def quotes(self, symbols: list[str]) -> list[Quote]:
        import httpx

        out: list[Quote] = []
        async with httpx.AsyncClient(timeout=self._timeout) as http:
            for s in symbols:
                r = await http.get(f"{self.BASE}/quote", params={"symbol": s, "token": self._key})
                r.raise_for_status()
                q = r.json()
                if q.get("c"):
                    out.append(Quote(s, float(q["c"]), float(q.get("dp") or 0.0), float(q.get("pc") or 0.0)))
        return out

    async def news(self, symbol: str, days: int = 3, limit: int = 5) -> list[dict[str, str]]:
        import httpx

        today = date.today()
        async with httpx.AsyncClient(timeout=self._timeout) as http:
            r = await http.get(
                f"{self.BASE}/company-news",
                params={
                    "symbol": symbol,
                    "from": str(today - timedelta(days=days)),
                    "to": str(today),
                    "token": self._key,
                },
            )
            r.raise_for_status()
        return [
            {"headline": n.get("headline", ""), "source": n.get("source", ""), "url": n.get("url", "")}
            for n in r.json()[:limit]
        ]
