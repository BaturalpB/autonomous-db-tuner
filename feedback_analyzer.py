"""HypoPG estimate minus verified gain, in percentage points."""


def feedback_summary(rows):
    count = successful = weak = 0
    signed = absolute = 0.0
    for row in rows:
        actual = row[9]
        error = row[4] - actual
        signed += error
        absolute += abs(error)
        count += 1
        if actual >= 10:
            successful += 1
        elif actual > 0:
            weak += 1

    return {
        "count": count,
        "mae_pp": absolute / count if count else None,
        "mean_error_pp": signed / count if count else None,
        "successful_pct": 100 * successful / count if count else None,
        "weak_pct": 100 * weak / count if count else None,
        "failed_pct": 100 * (count - successful - weak) / count if count else None,
    }
