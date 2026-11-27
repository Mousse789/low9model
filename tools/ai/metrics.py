"""Calculations behind the AI Trade page. Pure functions — no I/O — so each is unit-tested.

Credit
  cds_default_probability   default probability implied by a CDS spread (constant hazard)
  naive_distance_to_default Bharath & Shumway (2008) market-implied default probability

Growth
  monthly_growth            compound monthly growth between two dated values
  growth_steps              growth, doubling time and $ added per month between data points
  qoq                       quarter-over-quarter growth

Markets
  drawdown, sma, rel_return, realized_vol
"""
import math
from datetime import date

# ---------------- credit ----------------

def cds_default_probability(spread_bps, years, recovery=0.40):
    """Cumulative probability of default over `years` implied by a CDS spread, using the
    standard constant-hazard ("credit triangle") approximation:
        hazard  λ = spread / (1 - recovery)
        PD(T)     = 1 - exp(-λ T)
    Recovery of 40% is the market convention for senior unsecured CDS."""
    if spread_bps < 0 or not 0 <= recovery < 1 or years < 0:
        raise ValueError("invalid CDS inputs")
    hazard = (spread_bps / 1e4) / (1 - recovery)
    return 1 - math.exp(-hazard * years)

def norm_cdf(x):
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))

def naive_distance_to_default(equity_value, debt_face, equity_vol, drift, horizon=1.0):
    """Merton distance to default with the closed-form "naive" volatility approximation of
    Bharath & Shumway (2008), "Forecasting Default with the Merton Distance to Default Model",
    Review of Financial Studies 21(3):

        σ_D = 0.05 + 0.25 σ_E
        σ_V = E/(E+F) σ_E + F/(E+F) σ_D
        DD  = [ln((E+F)/F) + (μ - σ_V²/2) T] / (σ_V √T)
        PD  = N(-DD)

    E = market value of equity, F = face value of debt (debt due within a year plus half of
    longer-term debt, the KMV default point), σ_E = annualised equity volatility.
    μ = drift: Bharath & Shumway use the prior-year stock return (a real-world forecast); pass
    the risk-free rate instead for a risk-neutral probability, comparable with a CDS-implied one.
    Returns (DD, PD)."""
    E, F = float(equity_value), float(debt_face)
    if E <= 0 or F <= 0 or equity_vol <= 0 or horizon <= 0:
        raise ValueError("invalid distance-to-default inputs")
    sigma_d = 0.05 + 0.25 * equity_vol
    v = E + F
    sigma_v = E / v * equity_vol + F / v * sigma_d
    dd = (math.log(v / F) + (drift - 0.5 * sigma_v ** 2) * horizon) / (sigma_v * math.sqrt(horizon))
    return dd, norm_cdf(-dd)

def kmv_default_point(debt_current, debt_noncurrent):
    return debt_current + 0.5 * debt_noncurrent

# ---------------- growth ----------------

def months_between(d0, d1):
    return (date.fromisoformat(d1).toordinal() - date.fromisoformat(d0).toordinal()) / (365.25 / 12)

def monthly_growth(v0, v1, months):
    """Compound monthly growth rate that takes v0 to v1 in `months`."""
    if v0 <= 0 or v1 <= 0 or months <= 0:
        raise ValueError("growth needs positive values and a positive interval")
    return (v1 / v0) ** (1 / months) - 1

def doubling_months(g):
    """Months to double at monthly growth g (None if not growing)."""
    return math.log(2) / math.log(1 + g) if g > 0 else None

def growth_steps(points):
    """points: [(iso_date, value)] sorted by date -> one dict per consecutive pair."""
    out = []
    for (d0, v0), (d1, v1) in zip(points, points[1:]):
        m = months_between(d0, d1)
        g = monthly_growth(v0, v1, m)
        out.append({"from": d0, "to": d1, "months": m, "monthly": g, "annualized": (1 + g) ** 12 - 1,
                    "doubling_months": doubling_months(g), "added_per_month": (v1 - v0) / m})
    return out

def value_at(points, d):
    """Value on date d by log-linear interpolation between the surrounding points (growth is
    exponential, so interpolate on the log scale). None outside the range."""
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
    from datetime import timedelta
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

# ---------------- markets ----------------

def drawdown(closes):
    """Latest close relative to the highest close in the series (0 = at the high)."""
    peak = max(closes)
    return closes[-1] / peak - 1

def sma(closes, n):
    return sum(closes[-n:]) / n if len(closes) >= n else None

def rel_return(a, b, n):
    """Return of series a minus return of series b over the last n bars."""
    if len(a) <= n or len(b) <= n:
        return None
    return (a[-1] / a[-1 - n] - 1) - (b[-1] / b[-1 - n] - 1)

def realized_vol(closes, n=252):
    """Annualised standard deviation of daily log returns over the last n returns."""
    xs = closes[-(n + 1):]
    r = [math.log(xs[i] / xs[i - 1]) for i in range(1, len(xs))]
    if len(r) < 20:
        return None
    m = sum(r) / len(r)
    var = sum((x - m) ** 2 for x in r) / (len(r) - 1)
    return math.sqrt(var * 252)

# ---------------- status rules ----------------

def band(value, ok, danger, higher_is_worse=True):
    """'ok' / 'watch' / 'danger' for a value against two thresholds."""
    if value is None:
        return None
    if higher_is_worse:
        return "ok" if value < ok else "danger" if value >= danger else "watch"
    return "ok" if value > ok else "danger" if value <= danger else "watch"
