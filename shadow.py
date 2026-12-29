"""Read-only prioritization and lab review. Never apply a decision."""
from math import isfinite

from monitor_history import delta
from decision_budget import assess, measurement


def rank(rows):
    """Each row is (key, calls, mean_ms). Return descending workload time."""
    scores = []
    for key, calls, duration in rows:
        if type(calls) is not int or calls <= 0 or not isfinite(duration) or duration < 0:
            raise ValueError("Invalid observation")
        scores.append((key,calls*duration))
    return sorted(scores, key=lambda item: -item[1])


def shadow(pool, target, profile):
    period = delta(pool, target, profile, evidence=True)
    rows = [((r["userid"],r["queryid"]),r["delta"]["calls"],r["delta"]["mean_ms"])
            for r in period["queries"] if r["status"]=="measured"]
    scores = rank(rows)
    total = sum(x for _,x in scores)
    return dict(mode="shadow", applied=False, status=period["status"],
                records=period.get("records",[]),
                current_run=period.get("current_run"), previous_run=period.get("previous_run"),
                excluded=sum(r["delta"] is None for r in period["queries"]),
                decision="inspect" if total and period["status"]=="complete" else "abstain",
                priorities=[dict(userid=u,queryid=q,total_ms=t,share=t/total if total else None)
                            for (u,q),t in scores])


def review(before, after, size, capacity, *, committed=False):
    """Manual review gate for the SAME workload and portfolio, never authorization."""
    reasons = []
    if not committed:
        reasons.append("committed_workload_required")
    if type(size) is not int or type(capacity) is not int or not 0 < size <= capacity:
        reasons.append("storage")
    for field, reason in [("weighted_read_ms","no_read_gain"),("write_p95_ms","write_regression")]:
        a,b = before.get(field),after.get(field)
        if not all(type(v) in (int,float) and isfinite(v) and v>0 for v in (a,b)):
            reasons.append("missing_"+field)
        elif (b>=a if field=="weighted_read_ms" else b>a*1.10):
            reasons.append(reason)
    return dict(decision="abstain" if reasons else "manual_review",reasons=reasons,applied=False)


def review_mixed(before, after, limits):
    """Only this v4.3 gate accepts new committed benchmark pairs."""
    try:
        return assess(measurement(before), measurement(after), limits)
    except (ValueError, KeyError, TypeError, OverflowError):
        return dict(decision="abstain", reasons=["invalid_measurement_or_budget"],
                    reward=None, applied=False)
