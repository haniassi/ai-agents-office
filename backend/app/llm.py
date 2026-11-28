"""The only place the project talks to Claude.

Every call goes through here so that it can be:
- routed to the right model tier (fast = Haiku, smart = Sonnet),
- served from the response cache when the same question was asked recently,
- sent with prompt caching on the (stable) system prompt,
- metered: tokens -> dollars -> ledger -> live event for the office.
"""

from __future__ import annotations

import asyncio
import inspect
import json
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from .cache import ResponseCache, make_key
from .events import EventBus, Kind
from .ledger import CostLedger
from .pricing import Usage, cost_of, estimate_cost


class Tier(StrEnum):
    FAST = "fast"  # classification, summaries, short plans
    SMART = "smart"  # analysis, writing on the user's behalf


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    parameters: dict[str, Any]
    fn: Callable[..., Any] | Callable[..., Awaitable[Any]]

    def schema(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "input_schema": {"type": "object", **self.parameters},
        }


@dataclass
class LLMResult:
    text: str
    data: dict[str, Any] | None = None
    model: str = ""
    usage: Usage = field(default_factory=Usage)
    cost: float = 0.0
    cached: bool = False


class BudgetExceeded(RuntimeError):
    pass


class LLMClient:
    def __init__(
        self,
        *,
        models: dict[Tier, str],
        bus: EventBus,
        ledger: CostLedger,
        cache: ResponseCache | None = None,
        client: Any | None = None,
        api_key: str = "",
        daily_budget_usd: float | None = None,
        max_turns: int = 6,
    ) -> None:
        self._models = models
        self._bus = bus
        self._ledger = ledger
        self._cache = cache
        self._client = client
        self._api_key = api_key
        self._daily_budget = daily_budget_usd
        self._max_turns = max_turns

    # ------------------------------------------------------------------ public API
    async def ask(
        self,
        *,
        agent: str,
        tier: Tier,
        system: str,
        prompt: str,
        tools: list[Tool] | None = None,
        max_tokens: int = 1024,
        label: str = "Thinking",
        use_cache: bool = True,
    ) -> LLMResult:
        """Free-form answer, optionally with tools the model may call."""
        return await self._run(agent, tier, system, prompt, tools or [], None, max_tokens, label, use_cache)

    async def extract(
        self,
        *,
        agent: str,
        tier: Tier,
        system: str,
        prompt: str,
        name: str,
        schema: dict[str, Any],
        max_tokens: int = 1024,
        label: str = "Thinking",
        use_cache: bool = True,
    ) -> LLMResult:
        """Structured output: the model is forced to answer by calling a single tool whose input is our JSON schema."""
        sink = Tool(
            name=name, description="Return the result in this exact structure.", parameters=schema, fn=lambda **kw: kw
        )
        return await self._run(agent, tier, system, prompt, [sink], name, max_tokens, label, use_cache)

    # ------------------------------------------------------------------ internals
    async def _run(self, agent, tier, system, prompt, tools, forced, max_tokens, label, use_cache) -> LLMResult:
        model = self._models[tier]
        key = make_key(model, system, prompt, [t.name for t in tools], forced)

        if use_cache and self._cache and (hit := self._cache.get(key)) is not None:
            saved = hit.get("cost", 0.0)
            self._ledger.record_cache_hit(agent, saved)
            self._bus.emit(agent, Kind.CODE, f"{label} (cached answer)", model=model, saved=saved)
            return LLMResult(text=hit["text"], data=hit.get("data"), model=model, cost=0.0, cached=True)

        self._check_budget()
        self._bus.emit(agent, Kind.LLM_START, label, model=model)

        client = self._get_client()
        tool_map = {t.name: t for t in tools}
        messages: list[dict[str, Any]] = [{"role": "user", "content": prompt}]
        usage = Usage()
        text, data = "", None

        try:
            for _ in range(self._max_turns):
                kwargs: dict[str, Any] = {
                    "model": model,
                    "max_tokens": max_tokens,
                    # Stable system prompt -> prompt caching makes repeat calls cheaper.
                    "system": [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
                    "messages": messages,
                }
                if tools:
                    kwargs["tools"] = [t.schema() for t in tools]
                if forced:
                    kwargs["tool_choice"] = {"type": "tool", "name": forced}

                resp = await client.messages.create(**kwargs)
                usage = usage + Usage.from_api(resp.usage)
                blocks = list(resp.content)

                if forced:
                    data = next(
                        (b.input for b in blocks if getattr(b, "type", "") == "tool_use" and b.name == forced), None
                    )
                    text = json.dumps(data, ensure_ascii=False) if data is not None else ""
                    break

                if resp.stop_reason != "tool_use":
                    text = "".join(getattr(b, "text", "") for b in blocks if getattr(b, "type", "") == "text").strip()
                    break

                messages.append({"role": "assistant", "content": blocks})
                messages.append({"role": "user", "content": await self._run_tools(blocks, tool_map)})
            else:
                text = text or "Stopped: too many tool steps."
        except Exception as exc:
            self._bus.emit(agent, Kind.ERROR, f"{label} failed: {exc}", model=model)
            raise

        cost = cost_of(model, usage)
        self._ledger.record_llm(agent, cost, usage)
        self._bus.emit(
            agent, Kind.LLM_DONE, _first_line(text) or label, model=model, cost=cost, data={"tokens": usage.total}
        )
        if use_cache and self._cache:
            self._cache.set(key, {"text": text, "data": data, "cost": cost})
        return LLMResult(text=text, data=data, model=model, usage=usage, cost=cost)

    async def _run_tools(self, blocks: list[Any], tool_map: dict[str, Tool]) -> list[dict[str, Any]]:
        results = []
        for block in blocks:
            if getattr(block, "type", "") != "tool_use":
                continue
            tool = tool_map.get(block.name)
            try:
                if tool is None:
                    raise KeyError(f"unknown tool {block.name}")
                if inspect.iscoroutinefunction(tool.fn):
                    out = await tool.fn(**block.input)
                else:  # run blocking I/O off the event loop
                    out = await asyncio.to_thread(tool.fn, **block.input)
                content, is_error = json.dumps(out, default=str, ensure_ascii=False)[:20_000], False
            except Exception as exc:  # the model sees the error and can recover
                content, is_error = f"Error: {exc}", True
            results.append({"type": "tool_result", "tool_use_id": block.id, "content": content, "is_error": is_error})
        return results

    def _check_budget(self) -> None:
        if self._daily_budget is not None and self._ledger.snapshot()["spent"] >= self._daily_budget:
            raise BudgetExceeded(f"Daily LLM budget of ${self._daily_budget:.2f} reached")

    def _get_client(self) -> Any:
        if self._client is None:
            from anthropic import AsyncAnthropic  # imported lazily so tests and demo mode need no API key

            self._client = AsyncAnthropic(api_key=self._api_key or None)
        return self._client

    def estimate(self, tier: Tier, input_tokens: int, output_tokens: int) -> float:
        """Cost of a call we avoided; used for the 'saved by code' counter."""
        return estimate_cost(self._models[tier], input_tokens, output_tokens)


_MD = re.compile(r"(\*\*|__|`|^#{1,6}\s*|^[-*•]\s+|^>\s*)", re.M)


def plain(text: str) -> str:
    """Strip common Markdown so short status lines read cleanly in the office."""
    return re.sub(r"\s+", " ", _MD.sub("", text)).strip()


def _first_line(text: str, limit: int = 70) -> str:
    line = next((plain(ln) for ln in text.splitlines() if plain(ln)), "")
    return line if len(line) <= limit else line[: limit - 1] + "…"
