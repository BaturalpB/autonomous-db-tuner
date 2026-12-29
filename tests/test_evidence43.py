"""Recompute release evidence. Do not rely on producer success flags."""
import json
from pathlib import Path

import pytest

from approval_lab import check_record
from planner_eval import family_metrics, FAMILIES
from shadow_record import digest
from tools.reliability42 import regression


def evidence(name):
    return json.loads((Path(__file__).resolve().parents[1]/"evidence43"/(name+".json")).read_text())


def test_compare_evidence():
    results = evidence("comparison")
    assert len(results["targets"])==2
    for pair in results["targets"]:
        a,b = pair["old"]["samples"],pair["new"]["samples"]
        assert len(a)==len(b)==600
        assert regression(a,b)==pair
        assert pair["passed"] and not pair["new"]["errors"] and pair["change_pct"]<=10


@pytest.mark.parametrize("name",["proof","proof_first"])
def test_proof_evidence(name):
    evidence_row = evidence(name)
    record = evidence_row["record"]
    check_record(record)
    forecast = evidence_row["forecast"]
    assert digest({k:v for k,v in forecast.items() if k!="forecast_id"})==forecast["forecast_id"]
    assert forecast["calibration_id"]==evidence_row["calibration"]["evidence_id"]
    assert forecast["expected_gain_pct"]==evidence_row["calibration"]["measured_read_gain_pct"]
    for proof in [evidence_row["proof"],evidence_row["calibration"]]:
        assert proof["record_id"]==record["record_id"] and proof["candidate_id"]==record["candidate_id"]
        assert proof["target_id"]==record["target_id"] and proof["lab"]!=record["database_id"]
        assert digest({k:v for k,v in proof.items() if k!="evidence_id"})==proof["evidence_id"]
        a,b,c,d = proof["read_trials_ms"]
        assert proof["measured_read_gain_pct"]==pytest.approx(100*(1-(b+c)/(a+d)))
        assert proof["actual_bytes"]<=proof["capacity"]
    assert sorted(r["state"] for r in evidence_row["attempts"])==["denied","rolled_back"]
    assert evidence_row["indexes_after"]==[0,0]


def test_family_evidence():
    result = evidence("families")
    used = set()
    for part in ("train","validation","test"):
        rows = result[part]
        assert len(rows)==100
        for r in rows:
            assert (r["family"],r["k"]) not in used
            used.add((r["family"],r["k"]))
    for name in FAMILIES:
        info = result["families"][name]
        rows = [r for r in result["test"] if r["family"]==name]
        assert len(rows)==20
        for key,score in info["test"].items():
            assert family_metrics(rows,key)==pytest.approx(score)
        best = min(info["validation"],key=lambda k:(info["validation"][k]["mae_ms"],
                                                     info["validation"][k]["p95_ms"]))
        assert best==info["selected"]


def test_mixed_evidence():
    result = evidence("mixed")
    rows = result["rows"]
    for profile in ("read_heavy","balanced","write_heavy","shift"):
        subset = [r for r in rows if r["profile"]==profile]
        assert [r["trial"] for r in subset]==list(range(8))
        for r in subset:
            start,decision,end = r["seconds"]
            assert start<decision<end
            previous = r["prior_run"]
            assert previous["workload"]!=r["pair"][0]["workload"]
            assert previous["write_ms"]["n"]/previous["all_ms"]["n"]==r["prior"]["write_ratio"]
            assert all(x["committed"] for x in r["pair"])
            assert [w["indexed"] for w in r["pair"]]==[bool(r["trial"]%2),not r["trial"]%2]
            assert not r["review"]["applied"]
