"""Look-ahead detection.

A strategy's decision at bar t may depend only on bars 0..t. So for any cut point T:
  * truncation:  running on bars[:T] must give exactly the same signals for bars < T
                 as running on the full series;
  * scrambling:  replacing every bar from T on with random prices must not change any
                 signal before T.
If either differs, the strategy (or an indicator inside it) read data it could not have
had. The streaming API makes this hard to do by accident, but a strategy that loads its
own arrays, caches across symbols, or uses a global would be caught here.
"""
import random

from .bars import Bars
from .study import Bar

def _copy(b, upto=None):
    c = Bars(b.sym)
    n = len(b) if upto is None else upto
    c.d, c.o, c.h, c.l, c.c, c.v = b.d[:n], b.o[:n], b.h[:n], b.l[:n], b.c[:n], b.v[:n]
    c.div = {i: v for i, v in b.div.items() if i < n}
    return c

def signals(strategy, bars, cal):
    st = strategy.prepare(bars) if hasattr(strategy, "prepare") else strategy.new_state()
    bar, out = Bar(), []
    bar.sym = bars.sym
    for i in range(len(bars)):
        bar.day, bar.open, bar.high, bar.low, bar.close, bar.volume = (
            bars.d[i], bars.o[i], bars.h[i], bars.l[i], bars.c[i], bars.v[i])
        bar.week_end = cal.is_week_end(bars.d[i])
        out.append(bool(strategy.on_bar(st, bar)))
    return out

def check(strategy, bars, cal, cuts=25, seed=1):
    """Returns a list of violations (empty = no look-ahead found)."""
    rng = random.Random(seed)
    full = signals(strategy, bars, cal)
    n = len(bars)
    problems = []
    for _ in range(cuts):
        T = rng.randrange(10, n) if n > 10 else n
        if signals(strategy, _copy(bars, T), cal) != full[:T]:
            problems.append(f"{bars.sym}: signals before bar {T} change when later bars are removed")
        s = _copy(bars)
        for i in range(T, n):
            p = s.c[i - 1] * (1 + rng.uniform(-0.2, 0.2))
            s.o[i], s.c[i] = p, p * (1 + rng.uniform(-0.05, 0.05))
            s.h[i], s.l[i] = max(s.o[i], s.c[i]) * 1.01, min(s.o[i], s.c[i]) * 0.99
        if signals(strategy, s, cal)[:T] != full[:T]:
            problems.append(f"{bars.sym}: signals before bar {T} change when later prices are scrambled")
    return problems
