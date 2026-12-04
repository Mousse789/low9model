"""Synthetic data and fakes for the bt test suite (no network, no snapshot needed)."""
import random
from datetime import date, timedelta

from bt.bars import Bars, Calendar

def weekdays(n, start=date(2020, 1, 6)):
    out, d = [], start
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d.toordinal())
        d += timedelta(days=1)
    return out

def make_bars(sym, days, closes, opens=None, highs=None, lows=None, divs=None, vols=None):
    b = Bars(sym)
    n = len(closes)
    b.d = list(days[:n])
    b.c = [float(x) for x in closes]
    b.o = [float(x) for x in (opens or closes)]
    b.h = [float(x) for x in (highs or [max(o, c) for o, c in zip(b.o, b.c)])]
    b.l = [float(x) for x in (lows or [min(o, c) for o, c in zip(b.o, b.c)])]
    b.v = [float(x) for x in (vols or [1e6] * n)]
    b.div = dict(divs or {})
    return b

def random_walk(sym, days, seed, start=50.0, vol=0.02):
    rng = random.Random(seed)
    c, o, closes, opens = start, start, [], []
    for _ in days:
        o = c * (1 + rng.gauss(0, vol / 3))
        c = o * (1 + rng.gauss(0, vol))
        opens.append(round(o, 2)); closes.append(round(c, 2))
    return make_bars(sym, days, closes, opens)

class FakeSnapshot:
    id = "fake"
    def __init__(self, bars):
        self.bars = bars
    def status(self, sym):
        return "ok" if sym in self.bars else None
    def fingerprint(self):
        return "fake"

class FakeLoader:
    """Serves synthetic Bars; adds flat benchmark/index series so excess return = net return."""
    def __init__(self, bars, days):
        self.cal = Calendar(days)
        flat = lambda s: make_bars(s, days, [100.0] * len(days))
        self.bars = {"^GSPC": flat("^GSPC"), "^SP500TR": flat("^SP500TR"), "SPY": flat("SPY"), **bars}
    def load(self, sym, check_calendar=True):
        return self.bars.get(sym)

class AllMembers:
    name = "all"
    def __init__(self, syms):
        self.pool = sorted(syms)
    def mask(self, sym, days):
        return [True] * len(days)
    def members(self, day):
        return set(self.pool)
    def backfilled(self, day):
        return False
    def describe(self):
        return "every symbol, every day"

# A hand-built series whose TD buy setup completes on bar 13.
#   bars 0-4 rise, bar 5 flips (99 < 101 after 104 > 100), bars 5..13 each close below the
#   close 4 bars earlier, bar 14 extends to 10, bar 15 resets.
GOLDEN_CLOSES = [100, 101, 102, 103, 104, 99, 98, 97, 96, 95, 94, 93, 92, 91, 93, 96, 97, 98]
GOLDEN_OPENS = list(GOLDEN_CLOSES)
GOLDEN_OPENS[14] = 90.5
GOLDEN_COUNTS = [0, 0, 0, 0, 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 0, 0, 0]
