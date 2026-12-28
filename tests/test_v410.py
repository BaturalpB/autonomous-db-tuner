import pytest

from live_advisor import advise


def analyze(rows, indexes=()):
    tables = {("s", "t"): dict(columns=["id", "flag"], indexes=indexes)}
    return advise(tables, [], [(i, q, 1, ms) for i, (q, ms) in enumerate(rows)])


@pytest.mark.parametrize("sql,expected,status", [
    ("select * from s.t where id=1", ["id"], "suggested"),
    ("select * from t where id=1", [], "unqualified_table"),
    ("select * from s.t where id=1 or flag=2", [], "unsupported"),
    ("select * from s.t where id>5", ["id"], "suggested"),
    ("select * from s.t where flag='a;b';", ["flag"], "suggested"),
    ("select * from s.t where id=id", [], "same_relation"),
    ("select * from s.t where (id=1) is false", [], "unsupported"),
    ("select * from s.t as a(flag,id) where a.id=7", ["flag"], "suggested"),
    ("select * from s.t where id=1 and flag=2", ["flag","id","id"], "suggested"),
    ('select * from s.t a("Key") where "Key"=5', ["id"], "suggested"),
    ("select * from s.t a(flag) where a.flag=5", [], "ambiguous_alias"),
    ("select * from s.t a join s.t b on a.id=b.flag", ["flag","id"], "suggested"),
    ("select * from s.t where (id=1 and flag>2)", ["flag","id","id"], "suggested"),
    ("select * from s.t where missing=2", [], "unknown_column"),
    ("select * from s.t where not (id=1)", [], "unsupported"),
    ("select * from s.t where id=1; select 2", [], "rejected"),
    ("select (", [], "parse_error"),
])
def test_resolution(sql, expected, status):
    report = analyze([(sql, 100)])
    assert [s["columns"][0] for s in sorted(report["suggestions"], key=lambda x: x["columns"])] == expected
    assert report["coverage"]["reasons"] == {status: 1}
    assert report["coverage"]["resolved_ms"] == (100 if status == "suggested" else 0)


def test_coverage():
    report = analyze([("select * from s.t where id=5", 10),
                      ("select * from t where id=6", 90)], [["id"]])
    c = report["coverage"]
    assert c["query_pct"] == 50 and c["workload_pct"] == 10
    assert c["reasons"] == {"indexed": 1, "unqualified_table": 1}
    assert not report["suggestions"] and report["skipped"] == 0
    assert analyze([])["coverage"]["query_pct"] is None
    assert analyze([("select 1", 0)])["coverage"]["workload_pct"] is None
    assert analyze([("select 1; select 2", 50), ("select (", 20)])["skipped"] == 2
