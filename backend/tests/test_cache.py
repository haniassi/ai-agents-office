from app.cache import ResponseCache, make_key


def test_ttl_expiry():
    now = [1000.0]
    c = ResponseCache(ttl_s=60, clock=lambda: now[0])
    c.set("k", {"v": 1})
    assert c.get("k") == {"v": 1}
    now[0] += 61
    assert c.get("k") is None


def test_keys_are_stable_and_order_independent():
    assert make_key({"a": 1, "b": 2}) == make_key({"b": 2, "a": 1})
    assert make_key("x") != make_key("y")


def test_persists_to_disk(tmp_path):
    p = tmp_path / "c.json"
    ResponseCache(60, p).set("k", "v")
    assert ResponseCache(60, p).get("k") == "v"
