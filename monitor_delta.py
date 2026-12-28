"""Compare adjacent captures from one verified target, never bridge unknowns."""


def metrics(calls, ms, seconds):
    return dict(calls=calls, total_ms=ms, mean_ms=ms / calls if calls else None,
                calls_per_second=calls / seconds)


def compare(previous, current, seconds):
    def unknown(reason):
        return dict(status=reason, queries=[], observed=None)

    if not previous or not current:
        return unknown("missing_counters")
    if seconds <= 0:
        return unknown("invalid_interval")
    for sample in (current, previous):
        if sample["status"] != "available":
            return unknown(sample["status"])
    for key in ("restart", "reset", "dealloc", "observer"):
        if previous[key] != current[key]:
            return unknown(key + "_changed")

    def by_role(sample):
        return {(row["userid"], row["queryid"]): row for row in sample["rows"]}

    before, after = by_role(previous), by_role(current)
    if not before and not after:
        return unknown("empty_sample")
    queries = []
    calls = valid = 0
    ms = 0.0
    for key in sorted(before.keys() | after.keys()):
        row = dict(userid=key[0], queryid=key[1], delta=None)
        queries.append(row)
        if key not in before:
            row["status"] = "entered_sample"
            continue
        if key not in after:
            row["status"] = "left_sample"
            continue
        count = after[key]["calls"] - before[key]["calls"]
        duration = after[key]["total_ms"] - before[key]["total_ms"]
        if count < 0 or duration < 0:
            row["status"] = "counter_decreased"
        elif count == 0 and duration != 0:
            row["status"] = "inconsistent"
        else:
            valid += 1
            calls += count
            ms += duration
            row.update(status="measured" if count else "idle",
                       delta=metrics(count, duration, seconds))
    queries.sort(key=lambda q: -q["delta"]["total_ms"] if q["delta"] else 1)
    status = "complete" if valid == len(queries) else "partial" if valid else "no_overlap"
    return dict(status=status, queries=queries,
                observed=metrics(calls, ms, seconds) if valid else None)
