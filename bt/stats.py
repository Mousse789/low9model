"""Statistics that say how far a number can be trusted.

Signals cluster in time — one selloff can trigger a low-9 on hundreds of stocks the same
day, and those trades are not independent. Treating them as independent overstates
confidence. Every interval here is a bootstrap that resamples whole signal DATES, so a
crowded day moves the estimate as one unit.

Two baselines answer two different questions:
  base rate        how often ANY eligible stock-day wins over the same horizon
                   ("is this better than entering at random?")
  same-day base    how often the OTHER eligible stocks won when entered on the same days
                   ("is this better than just buying the market on those days?") — this
                   removes the effect of signals clustering in market-wide selloffs.
"""
import random

def percentile(sorted_vals, p):
    if not sorted_vals:
        return None
    k = (len(sorted_vals) - 1) * p
    lo = int(k); hi = min(lo + 1, len(sorted_vals) - 1)
    return sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * (k - lo)

class DateGroups:
    """Per-date sums of outcomes: [n, wins, sum net return, sum excess return]."""
    __slots__ = ("by_date",)

    def __init__(self):
        self.by_date = {}

    def add(self, day, win, net, excess):
        g = self.by_date.get(day)
        if g is None:
            g = self.by_date[day] = [0, 0, 0.0, 0.0]
        g[0] += 1; g[1] += win; g[2] += net; g[3] += excess

    def subset(self, keep):
        out = DateGroups()
        out.by_date = {d: g for d, g in self.by_date.items() if keep(d)}
        return out

    def totals(self):
        t = [0, 0, 0.0, 0.0]
        for g in self.by_date.values():
            for i in range(4):
                t[i] += g[i]
        return t

def _same_day_arrays(signals, base):
    K, W, E = [], [], []
    for d, (k, w, _, _) in signals.by_date.items():
        n_d, w_d = base.by_date[d][0], base.by_date[d][1]
        K.append(k); W.append(w); E.append(k * w_d / n_d)
    return K, W, E

def same_day_edge_diff(sig_a, base_a, sig_b, base_b, B=2000, seed=11, level=0.95):
    """Same-day edge of set A minus that of set B (e.g. bear days minus bull days), with a
    bootstrap interval that resamples each set's dates independently."""
    A, Bs = _same_day_arrays(sig_a, base_a), _same_day_arrays(sig_b, base_b)
    if not A[0] or not Bs[0]:
        return {"diff": None, "ci": (None, None)}

    def edge(arrs, ix):
        K, W, E = arrs
        k = sum(K[i] for i in ix)
        return (sum(W[i] for i in ix) - sum(E[i] for i in ix)) / k

    ia, ib = list(range(len(A[0]))), list(range(len(Bs[0])))
    point = edge(A, ia) - edge(Bs, ib)
    rng = random.Random(seed)
    boots = sorted(edge(A, rng.choices(ia, k=len(ia))) - edge(Bs, rng.choices(ib, k=len(ib))) for _ in range(B))
    tail = (1 - level) / 2
    return {"diff": point, "ci": (percentile(boots, tail), percentile(boots, 1 - tail)), "level": level,
            "p_le_0": sum(1 for v in boots if v <= 0) / B}

def summarize(signals, base, B=2000, seed=7, level=0.95):
    """signals, base: DateGroups for the signal trades and for every eligible stock-day.
    Every signal is itself an eligible stock-day, so each signal date has a same-day base.
    `level` sets the width of every interval (0.95 -> 2.5th..97.5th percentile)."""
    dates = sorted(signals.by_date)
    if not dates:
        return {"n": 0, "n_dates": 0}
    bn, bw, bs, bx = base.totals()
    base_rate, base_mean, base_excess = bw / bn, bs / bn, bx / bn

    K, W, S, X, E = [], [], [], [], []
    for d in dates:
        k, w, s, x = signals.by_date[d]
        n_d, w_d = base.by_date[d][0], base.by_date[d][1]
        K.append(k); W.append(w); S.append(s); X.append(x); E.append(k * w_d / n_d)
    idx = list(range(len(dates)))
    gk, gw, gs, gx, ge = K.__getitem__, W.__getitem__, S.__getitem__, X.__getitem__, E.__getitem__

    def point(ix):
        k, w, e = sum(map(gk, ix)), sum(map(gw, ix)), sum(map(ge, ix))
        return w / k, (w - e) / k, sum(map(gs, ix)) / k, sum(map(gx, ix)) / k

    wr, edge_sd, mean_net, mean_exc = point(idx)
    rng = random.Random(seed)
    n = len(dates)
    boots = [[], [], [], []]
    for _ in range(B):
        p = point(rng.choices(idx, k=n))
        for j in range(4):
            boots[j].append(p[j])
    for b in boots:
        b.sort()
    tail = (1 - level) / 2
    ci = [(percentile(b, tail), percentile(b, 1 - tail)) for b in boots]
    k_total = sum(K)
    return {
        "n": k_total, "n_dates": n, "level": level,
        "win_rate": wr, "win_rate_ci": ci[0],
        "base_rate": base_rate, "base_n": bn,
        "edge": wr - base_rate, "edge_ci": (ci[0][0] - base_rate, ci[0][1] - base_rate),
        "edge_same_day": edge_sd, "edge_same_day_ci": ci[1],
        "mean_net": mean_net, "mean_net_ci": ci[2], "base_mean_net": base_mean,
        "mean_excess": mean_exc, "mean_excess_ci": ci[3], "base_mean_excess": base_excess,
        "p_edge_le_0": sum(1 for v in boots[0] if v <= base_rate) / B,
        "p_edge_same_day_le_0": sum(1 for v in boots[1] if v <= 0) / B,
    }
