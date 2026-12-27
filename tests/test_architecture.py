from pathlib import Path

from tools.import_graph import audit, cycles


def test_application_dependencies():
    result = audit(Path(__file__).resolve().parents[1])
    assert not result["cycles"]
    for entry in ("api", "tuner_cli"):
        assert result["imports"][entry]["fan_in"] == 0


def test_nested_and_relative_cycle(tmp_path):
    package = tmp_path / "sample"
    package.mkdir()
    (package / "__init__.py").touch()
    (package / "a.py").write_text("from . import b")
    (package / "b.py").write_text("def run():\n    import sample.a")
    result = audit(tmp_path)
    assert not result["top_level_cycles"]
    assert result["cycles"] == [("sample.a", "sample.b")]


def test_cycle_groups():
    assert cycles({"a": {"b"}, "b": {"a", "c"}, "c": {"c"}, "d": {"a"}}) == [
        ("a", "b"), ("c",)]


def test_catalog_isolation():
    result = audit(Path(__file__).resolve().parents[1])
    for name, edges in result["imports"].items():
        if name.startswith("workloads."):
            assert all(target.startswith("workloads.") for target in edges["top"] + edges["nested_only"])
    assert result["imports"]["schema_seed"]["fan_in"] == 0


def test_catalog_compatibility():
    import complex_workload
    import root_cause
    import schema_seed
    from demo.schema import DDL
    from demo.seed import seed
    from workloads.catalog import BASIC, COMPLEX, QUERIES

    assert list(QUERIES) == [f"{prefix}{i}" for prefix in "QC" for i in range(1, 6)]
    assert schema_seed.WORKLOAD is BASIC
    assert complex_workload.WORKLOAD is COMPLEX
    assert root_cause.QUERIES is QUERIES
    assert schema_seed.seed is seed and schema_seed.DDL == DDL


def test_workload_replay():
    from unittest.mock import Mock, call
    from workloads.basic import WORKLOAD, run_workload

    db = Mock()
    run_workload(db)
    assert db.execute.call_args_list == [call(q) for q in WORKLOAD.values()] * 5
