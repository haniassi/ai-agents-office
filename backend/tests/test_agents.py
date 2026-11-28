from datetime import date

from app.agents.assistant import due_reminders
from app.agents.atc import triage
from app.agents.investor import build_positions, find_alerts
from app.agents.learning import changed_notes, upcoming
from app.integrations.market import Quote
from app.integrations.outlook import Email


def email(id, sender, subject="Hello", preview="", importance="normal"):
    return Email(id, subject, sender, preview, "2026-11-26T08:00:00Z", importance)


def test_alerts_only_above_threshold():
    quotes = [Quote("NVDA", 100, 4.2, 96), Quote("GLD", 200, -0.4, 201), Quote("ANT", 90, -3.0, 93)]
    assert [q.symbol for q in find_alerts(quotes, 3.0)] == ["NVDA", "ANT"]


def test_positions_and_pnl():
    holdings = [
        {"symbol": "NVDA", "quantity": 10, "buy_price": 80},
        {"symbol": "MISSING", "quantity": 1, "buy_price": 1},
    ]
    (p,) = build_positions(holdings, [Quote("NVDA", 100, 1.0, 99)])
    assert p.pnl == 200 and round(p.pnl_pct, 1) == 25.0


def test_triage_funnel():
    emails = [
        email("1", "boss@atc.com"),
        email("2", "noreply@shop.com", "Big sale"),
        email("3", "colleague@atc.com", "Need approval today"),
        email("4", "friend@mail.com", "Lunch?"),
        email("5", "x@vendor.com", importance="high"),
    ]
    t = triage(emails, vip_senders=["boss@atc.com"], urgent_keywords=["approval"])
    assert [e.id for e in t.important] == ["1", "3", "5"]
    assert [e.id for e in t.ignored] == ["2"]
    assert [e.id for e in t.unsure] == ["4"]


def test_triage_vip_domain():
    t = triage([email("1", "anyone@atc.com")], vip_senders=["@atc.com"], urgent_keywords=[])
    assert [e.id for e in t.important] == ["1"]


def test_upcoming_deadlines_sorted_and_bounded():
    d = [
        {"title": "late", "due": "2026-12-30"},
        {"title": "b", "due": "2026-12-05"},
        {"title": "a", "due": "2026-12-01"},
        {"title": "past", "due": "2026-11-01"},
    ]
    assert [x["title"] for x in upcoming(d, 14, today=date(2026, 11, 26))] == ["a", "b"]


def test_only_changed_notes_are_summarised(tmp_path):
    (tmp_path / "week1.md").write_text("gradient descent")
    (tmp_path / "README.md").write_text("ignore me")
    first = changed_notes(tmp_path, {})
    assert [p.name for p, _ in first] == ["week1.md"]
    known = {p.name: h for p, h in first}
    assert changed_notes(tmp_path, known) == []
    (tmp_path / "week1.md").write_text("gradient descent + momentum")
    assert len(changed_notes(tmp_path, known)) == 1


def test_due_reminders():
    r = [{"text": "gym", "when": "2026-11-27T18:00"}, {"text": "later", "when": "2026-12-20T09:00"}]
    assert [x["text"] for x in due_reminders(r, date(2026, 11, 27))] == ["gym"]
