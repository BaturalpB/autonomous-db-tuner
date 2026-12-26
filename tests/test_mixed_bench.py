from collections import Counter

import pytest

from mixed_bench import schedule, summarize


@pytest.mark.parametrize("profile,counts", [
    ("read_heavy", (90, 5, 4, 1)), ("balanced", (50, 20, 20, 10))
])
def test_workload(profile, counts):
    keys = set()
    for worker in range(4):
        ops = schedule(profile, worker, 0)
        assert ops == schedule(profile, worker, 0)
        assert ops != schedule(profile, worker, 1)
        assert Counter(k for k, _ in ops) == dict(zip(("select","insert","update","delete"), counts))
        for op, key in ops:
            if op != "select":
                assert key not in keys
                assert (key > 50000) == (op == "insert")
                keys.add(key)


def test_percentiles():
    data = [("select", n) for n in range(1, 21)] + [("insert", 10), ("update", 12), ("delete", 40)]
    result = summarize(data, 2)
    assert result["tps"] == 11.5
    assert result["read_ms"]["p95"] == 19
    assert result["write_ms"] == dict(n=3, p50=12, p95=40)
    assert result["all_ms"]["p95"] == 20


def test_invalid_profile():
    with pytest.raises(KeyError):
        schedule("bad", 0, 0)
