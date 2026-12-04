"""Calculations behind the AI Trade page. Pure functions — no I/O — so each is unit-tested."""
import math
from datetime import date, timedelta

def cds_default_probability(spread_bps, years, recovery=0.40):
    """Cumulative probability of default over `years` implied by a CDS spread, using the
    standard constant-hazard ("credit triangle") approximation:
        hazard  λ = spread / (1 - recovery)
        PD(T)     = 1 - exp(-λ T)
    Recovery of 40% is the market convention for senior unsecured CDS."""
    if spread_bps < 0 or not 0 <= recovery < 1 or years < 0:
        raise ValueError("invalid CDS inputs")
    return 1 - math.exp(-(spread_bps / 1e4) / (1 - recovery) * years)

def months_between(d0, d1):
    return (date.fromisoformat(d1).toordinal() - date.fromisoformat(d0).toordinal()) / (365.25 / 12)

def monthly_growth(v0, v1, months):
    """Compound monthly growth rate that takes v0 to v1 in `months`."""
    if v0 <= 0 or v1 <= 0 or months <= 0:
        raise ValueError("growth needs positive values and a positive interval")
    return (v1 / v0) ** (1 / months) - 1

def value_at(points, d):
    """Value on date d by log-linear interpolation between the surrounding [(iso_date, value)]
    points (growth is exponential, so interpolate on the log scale). None outside the range."""
    t = date.fromisoformat(d).toordinal()
    xs = [(date.fromisoformat(p).toordinal(), v) for p, v in points]
    for (t0, v0), (t1, v1) in zip(xs, xs[1:]):
        if t0 <= t <= t1:
            w = (t - t0) / (t1 - t0) if t1 > t0 else 0.0
            return math.exp(math.log(v0) + w * (math.log(v1) - math.log(v0)))
    return None

def window_growth(points, end, months):
    """Compound monthly growth over the `months` ending on `end` (interpolated); None if the
    window starts before the first point."""
    start = (date.fromisoformat(end) - timedelta(days=round(months * 365.25 / 12))).isoformat()
    v0, v1 = value_at(points, start), value_at(points, end)
    if v0 is None or v1 is None:
        return None
    return monthly_growth(v0, v1, months_between(start, end))

def qoq(values):
    """Quarter-over-quarter growth for a list of quarterly values (first entry is None)."""
    return [None] + [(b / a - 1) if a else None for a, b in zip(values, values[1:])]

def trend_label(latest, previous, tolerance=0.10):
    """Compare the latest growth rate with the one before: 'accelerating', 'steady' or
    'slowing'. Within ±tolerance (relative) counts as steady."""
    if latest is None or previous is None:
        return None
    if previous <= 0:
        return "accelerating" if latest > previous else "slowing"
    r = latest / previous
    return "accelerating" if r > 1 + tolerance else "slowing" if r < 1 - tolerance else "steady"

def band(value, ok, danger, higher_is_worse=True):
    """'ok' / 'watch' / 'danger' for a value against two thresholds."""
    if value is None:
        return None
    if higher_is_worse:
        return "ok" if value < ok else "danger" if value >= danger else "watch"
    return "ok" if value > ok else "danger" if value <= danger else "watch"
