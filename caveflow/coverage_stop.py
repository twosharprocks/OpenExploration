"""Decide whether another section pass is worthwhile after validating its fit."""
import math

DEFAULT_MIN_IMPROVEMENT_PCT = 5.0


def threshold(value):
    value = float(value)
    if not math.isfinite(value) or value < 0:
        raise ValueError("Minimum relative coverage improvement must be finite and nonnegative")
    return value


def decision(before, after, passed, min_improvement_pct=DEFAULT_MIN_IMPROVEMENT_PCT,
             tolerance_m=.10):
    import numpy as np
    """Measure net gain on paired, fixed reference samples, including any losses."""
    limit = threshold(min_improvement_pct)
    a, b = np.asarray(before), np.asarray(after)
    if (a.ndim != 1 or not a.size or a.shape != b.shape or
            not math.isfinite(tolerance_m) or tolerance_m <= 0 or
            any(not np.isfinite(v).all() or (v < 0).any() for v in (a, b))):
        raise ValueError("Expected paired finite distances in metres")
    old = a <= tolerance_m
    new = b <= tolerance_m if passed else old
    n0, n1 = int(old.sum()), int(new.sum())
    pct = 100 * (n1 - n0) / n0 if n0 else None
    if not passed:
        reason = "fit_rejected"
    elif n1 <= n0:
        reason = "no_net_gain"
    elif n1 == len(a):
        reason = "complete"
    elif n0 and pct < limit:
        reason = "below_threshold"
    else:
        reason = "continue"
    return dict(samples=len(a), tolerance_m=tolerance_m, covered_before=n0,
                covered_after=n1, gained=int((new & ~old).sum()), lost=int((old & ~new).sum()),
                improvement_pct=pct, min_improvement_pct=limit, reason=reason,
                continue_refinement=reason == "continue")


def remaining(names, previous):
    """A requested follow-up needs an explicit outcome for each section."""
    sections = previous.get("sections", {})
    result = []
    for name in names:
        flag = sections.get(name, {}).get("continue_refinement")
        if type(flag) is not bool:
            raise ValueError("Missing or invalid refinement decision for " + name)
        if flag:
            result.append(name)
    return result
