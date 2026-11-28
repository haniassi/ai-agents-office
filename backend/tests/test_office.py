import asyncio

from app.agents.base import Agent, Report
from app.agents.director import Director
from app.events import EventBus, Kind
from app.ledger import CostLedger
from app.llm import Tier
from tests.conftest import response, text_block


def test_quiet_check_costs_nothing_and_counts_savings(make_llm, bus, ledger):
    llm, fake = make_llm()

    class Quiet(Agent):
        id, name, tier = "inv", "AI Investor", Tier.SMART

        async def check(self):
            self.solved_by_code("No move over 3%")
            return Report(self.id, "quiet")

    agent = Quiet(llm=llm, bus=bus, ledger=ledger)
    asyncio.run(agent.run_once())
    snap = ledger.snapshot()
    assert fake.calls == [] and snap["spent"] == 0 and snap["saved"] > 0 and snap["code_share"] == 1.0
    assert bus.history[-1].kind == Kind.CODE


def test_director_skips_llm_when_nothing_new(make_llm, bus, ledger):
    llm, fake = make_llm(response([text_block("Top 3: ...")]))
    d = Director(llm=llm, bus=bus, ledger=ledger)
    d.receive(Report("inv", "NVDA +4%", urgent=True))
    assert bus.history[-1].kind == Kind.SAY
    first = asyncio.run(d.run_once())
    assert first.summary.startswith("Top 3") and len(fake.calls) == 1
    assert asyncio.run(d.run_once()) is None and len(fake.calls) == 1  # nothing new -> no LLM call


def test_agent_errors_become_events_not_crashes(make_llm, bus, ledger):
    llm, _ = make_llm()

    class Broken(Agent):
        id, name = "atc", "AI ATC"

        async def check(self):
            raise RuntimeError("Graph is down")

    assert asyncio.run(Broken(llm=llm, bus=bus, ledger=ledger).run_once()) is None
    assert bus.history[-1].kind == Kind.ERROR and "Graph is down" in bus.history[-1].text


def test_break_and_back(make_llm, bus, ledger):
    llm, _ = make_llm()

    class Idle(Agent):
        id, name = "asst", "AI Assistant"

        async def check(self):
            return None

    a = Idle(llm=llm, bus=bus, ledger=ledger)
    a.last_active -= 1000
    a.maybe_take_break(idle_s=300)
    asyncio.run(a.run_once())
    assert [e.kind for e in bus.history] == [Kind.BREAK, Kind.BACK]


def test_bus_drops_oldest_for_slow_subscribers():
    bus = EventBus(queue_size=2)
    q = bus.subscribe()
    for i in range(3):
        bus.emit("x", Kind.CODE, str(i))
    assert [q.get_nowait().text for _ in range(2)] == ["1", "2"]


def test_ledger_persists(tmp_path):
    from app.pricing import Usage

    path = tmp_path / "ledger.json"
    CostLedger(path).record_llm("dir", 0.02, Usage(100, 50))
    assert CostLedger(path).snapshot()["agents"]["dir"]["spent"] == 0.02


def test_office_wires_up_without_any_keys(tmp_path):
    from app.config import Settings
    from app.office import Office

    office = Office(Settings(anthropic_api_key="", finnhub_api_key="", ms_graph_token="", data_dir=tmp_path))
    assert list(office.everyone) == ["dir", "inv", "atc", "learn", "asst"]
    assert office.everyone["dir"].name == "HANI"
    report = asyncio.run(office.run_agent("inv"))  # no market key -> handled by code, no crash
    assert report is None and office.bus.history[-1].text == "Market data not configured"


def test_status_lines_are_plain_text(make_llm, bus, ledger):
    from app.llm import _first_line

    assert _first_line("## Summary\n- **Headlines** don't explain `ANT`") == "Summary"
    d = Director(llm=make_llm()[0], bus=bus, ledger=ledger)
    d.receive(Report("inv", "ANT +11.0%: - **Headlines don't clearly explain the move.**", urgent=True))
    assert bus.history[-1].text == "Noted: ANT +11.0%"
