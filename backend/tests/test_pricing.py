import pytest

from app.pricing import Usage, cost_of, estimate_cost


def test_sonnet_cost():
    # 1M in @ $2 + 1M out @ $10
    assert cost_of("claude-sonnet-5-5", Usage(1_000_000, 1_000_000)) == pytest.approx(12.0)


def test_haiku_is_much_cheaper_than_sonnet():
    assert estimate_cost("claude-haiku-5-5", 2000, 400) < estimate_cost("claude-sonnet-5-5", 2000, 400) / 10


def test_cache_reads_are_cheap():
    full = cost_of("claude-sonnet-5-5", Usage(input_tokens=10_000))
    cached = cost_of("claude-sonnet-5-5", Usage(cache_read_input_tokens=10_000))
    assert cached == pytest.approx(full * 0.05)


def test_usage_adds_up():
    assert (Usage(1, 2, 3, 4) + Usage(1, 1, 1, 1)).total == 14


def test_unknown_model_is_a_clear_error():
    with pytest.raises(KeyError, match="No price configured"):
        cost_of("gpt-x", Usage(1, 1))
