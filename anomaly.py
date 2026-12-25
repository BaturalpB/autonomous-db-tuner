"""Compare each measurement with previous runs of the same candidate."""
from collections import defaultdict, deque
from statistics import mean, pstdev


def detect_anomalies(rows, *, grouped=False):
    samples = defaultdict(lambda: deque(maxlen=30))
    events = defaultdict(list)
    for ident, date, template, index, _, _, _, before, after, gain in reversed(rows):
        alerts = events[ident]
        prefix = f"#{ident} {date} {template} {index}"
        if after > before * 1.1:
            alerts.append(f"{prefix} regresyon: {before:.3f} -> {after:.3f} ms")
        for stage, value in (("önce", before), ("sonra", after)):
            baseline = samples[template, index, stage]
            if len(baseline) >= 5:
                avg, sd = mean(baseline), pstdev(baseline)
                if value > avg * 1.1 and value - avg >= 3 * sd:
                    score = f"z={(value-avg)/sd:.2f}" if sd else "sabit geçmiş"
                    alerts.append(f"{prefix} gecikme ({stage}): {value:.3f} ms, "
                                  f"ortalama {avg:.3f} ms, {score}")
            baseline.append(value)
    if grouped:
        return dict(events)
    return [alert for group in events.values() for alert in group]
