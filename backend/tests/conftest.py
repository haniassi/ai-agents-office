import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.cache import ResponseCache  # noqa: E402
from app.events import EventBus  # noqa: E402
from app.ledger import CostLedger  # noqa: E402
from app.llm import LLMClient, Tier  # noqa: E402

MODELS = {Tier.FAST: "claude-haiku-5-5", Tier.SMART: "claude-sonnet-5-5"}


def text_block(text):
    return SimpleNamespace(type="text", text=text)


def tool_block(name, input, id="tu_1"):
    return SimpleNamespace(type="tool_use", name=name, input=input, id=id)


def response(blocks, stop="end_turn", inp=1000, out=200):
    return SimpleNamespace(
        content=blocks,
        stop_reason=stop,
        usage=SimpleNamespace(
            input_tokens=inp, output_tokens=out, cache_creation_input_tokens=0, cache_read_input_tokens=0
        ),
    )


class FakeAnthropic:
    """Replays scripted responses and records every request."""

    def __init__(self, *responses):
        self._responses = list(responses)
        self.calls = []
        self.messages = SimpleNamespace(create=self._create)

    async def _create(self, **kwargs):
        self.calls.append(kwargs)
        return self._responses.pop(0)


@pytest.fixture
def bus():
    return EventBus()


@pytest.fixture
def ledger():
    return CostLedger()


@pytest.fixture
def make_llm(bus, ledger):
    def _make(*responses, cache=True, budget=None):
        fake = FakeAnthropic(*responses)
        llm = LLMClient(
            models=MODELS,
            bus=bus,
            ledger=ledger,
            client=fake,
            cache=ResponseCache(3600) if cache else None,
            daily_budget_usd=budget,
        )
        return llm, fake

    return _make
