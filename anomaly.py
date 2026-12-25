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

def detect_ml_anomalies(rows, *, grouped=False):
    """Keep historical Z-score alerts and score each candidate's newest run."""
    events = detect_anomalies(rows, grouped=True)
    windows = defaultdict(list)
    for row in rows:  # history() returns newest first
        window = windows[row[2], row[3]]
        if len(window) < 31:
            window.append(row)

    for window in windows.values():
        latest, *baseline = window
        if len(baseline) < 15:
            continue
        from sklearn.ensemble import IsolationForest

        model = IsolationForest(n_estimators=32, n_jobs=1, random_state=42)
        model.fit([row[7:10] for row in baseline])
        if model.predict([latest[7:10]])[0] == -1:
            ident, date, template, index = latest[:4]
            events[ident].append(
                f"#{ident} {date} {template} {index} IsolationForest: "
                f"olağandışı süre veya kazanç ({latest[9]:.2f}%)"
            )
    if grouped:
        return events
    return [alert for group in events.values() for alert in group]
