import asyncio

import pytest

from app.events import Kind
from app.llm import BudgetExceeded, Tier, Tool
from tests.conftest import response, text_block, tool_block


def run(coro):
    return asyncio.run(coro)


def test_answer_is_metered_and_streamed(make_llm, bus, ledger):
    llm, fake = make_llm(response([text_block("All good")]))
    res = run(llm.ask(agent="inv", tier=Tier.SMART, system="sys", prompt="hi"))
    assert res.text == "All good"
    assert res.cost > 0
    assert ledger.snapshot()["agents"]["inv"]["llm_calls"] == 1
    kinds = [e.kind for e in bus.history]
    assert kinds == [Kind.LLM_START, Kind.LLM_DONE]
    # system prompt is sent with prompt caching enabled
    assert fake.calls[0]["system"][0]["cache_control"] == {"type": "ephemeral"}


def test_routing_uses_the_right_model(make_llm):
    llm, fake = make_llm(response([text_block("a")]), response([text_block("b")]))
    run(llm.ask(agent="a", tier=Tier.FAST, system="s", prompt="p1"))
    run(llm.ask(agent="a", tier=Tier.SMART, system="s", prompt="p2"))
    assert [c["model"] for c in fake.calls] == ["claude-haiku-5-5", "claude-sonnet-5-5"]


def test_same_question_is_served_from_cache(make_llm, ledger):
    llm, fake = make_llm(response([text_block("cached me")]))
    first = run(llm.ask(agent="learn", tier=Tier.FAST, system="s", prompt="same"))
    second = run(llm.ask(agent="learn", tier=Tier.FAST, system="s", prompt="same"))
    assert len(fake.calls) == 1
    assert second.cached and second.text == first.text and second.cost == 0
    totals = ledger.snapshot()["agents"]["learn"]
    assert totals["cache_hits"] == 1 and totals["saved"] == pytest.approx(first.cost)


def test_tool_loop_runs_tools_and_returns_final_text(make_llm):
    called = {}

    def get_price(symbol: str):
        called["symbol"] = symbol
        return {"price": 100}

    llm, fake = make_llm(
        response([tool_block("get_price", {"symbol": "NVDA"})], stop="tool_use"),
        response([text_block("NVDA is 100")]),
    )
    tool = Tool("get_price", "price", {"properties": {"symbol": {"type": "string"}}}, get_price)
    res = run(llm.ask(agent="inv", tier=Tier.SMART, system="s", prompt="price?", tools=[tool]))
    assert called == {"symbol": "NVDA"}
    assert res.text == "NVDA is 100"
    tool_result = fake.calls[1]["messages"][-1]["content"][0]
    assert tool_result["type"] == "tool_result" and not tool_result["is_error"]
    assert res.usage.total == 2400  # usage summed across both turns


def test_extract_forces_structured_output(make_llm):
    llm, fake = make_llm(response([tool_block("classify", {"important_ids": ["m1"]})], stop="tool_use"))
    res = run(
        llm.extract(
            agent="atc",
            tier=Tier.FAST,
            system="s",
            prompt="emails",
            name="classify",
            schema={"properties": {"important_ids": {"type": "array"}}},
        )
    )
    assert res.data == {"important_ids": ["m1"]}
    assert fake.calls[0]["tool_choice"] == {"type": "tool", "name": "classify"}


def test_budget_guard_blocks_calls(make_llm, ledger):
    from app.pricing import Usage

    ledger.record_llm("x", 5.0, Usage())
    llm, fake = make_llm(response([text_block("never")]), budget=1.0)
    with pytest.raises(BudgetExceeded):
        run(llm.ask(agent="x", tier=Tier.FAST, system="s", prompt="p", use_cache=False))
    assert fake.calls == []
