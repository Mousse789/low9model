"""Dual implementation: a deliberately plain, array-based re-implementation of the daily
low-9 study must reproduce the framework's numbers exactly — on synthetic random walks,
and on real snapshot symbols when a snapshot is present."""
import unittest

from bt.study import Study, MAX_ENTRY_GAP
from bt.strategies.low9 import DailyLow9, DailyHigh9
from tests.bt_helpers import AllMembers, FakeLoader, FakeSnapshot, random_walk, weekdays

H = (5, 10, 20, 60)
COST = 5 / 1e4

def plain_td_buy_counts(c, sell=False):
    """Array version, written independently of bt.signals."""
    n = len(c)
    if sell:
        below = [i >= 4 and c[i] > c[i - 4] for i in range(n)]
        flip = [i >= 5 and below[i] and c[i - 1] < c[i - 5] for i in range(n)]
    else:
        below = [i >= 4 and c[i] < c[i - 4] for i in range(n)]
        flip = [i >= 5 and below[i] and c[i - 1] > c[i - 5] for i in range(n)]
    out = [0] * n
    for i in range(n):
        if below[i]:
            out[i] = out[i - 1] + 1 if i and out[i - 1] else (1 if flip[i] else 0)
    return out

def plain_outcomes(b, cal_index, stale_day, mask, start, end, short=False, fires=None):
    """{h: {day: [n, wins, sum_net]}} by brute force, for daily low-9 (or high-9 short) signals,
    or for any precomputed list of firing bars."""
    if fires is None:
        fires = [c == 9 for c in plain_td_buy_counts(b.c, sell=short)]
    n = len(b)
    ended = b.d[-1] < stale_day
    res = {h: {} for h in H}
    for i in range(n):
        if not fires[i] or not mask[i] or not (start <= b.d[i] <= end):
            continue
        if i + 1 >= n or cal_index[b.d[i + 1]] - cal_index[b.d[i]] > MAX_ENTRY_GAP:
            continue
        for h in H:
            x = i + h
            if x >= n:
                if not ended:
                    continue
                x = n - 1
            divs = sum(b.div.get(k, 0.0) for k in range(i + 2, x + 1))
            if short:
                net = (b.o[i + 1] * (1 - COST) - b.c[x] * (1 + COST) - divs) / b.o[i + 1]
            else:
                net = (b.c[x] * (1 - COST) + divs) / (b.o[i + 1] * (1 + COST)) - 1
            g = res[h].setdefault(b.d[i], [0, 0, 0.0])
            g[0] += 1; g[1] += net > 0; g[2] += net
    return res

class DualTest(unittest.TestCase):
    def compare(self, study, loader, syms, mask_fn, name="daily_low9", fires_fn=None):
        cal = loader.cal
        idx = {d: i for i, d in enumerate(cal.days)}
        expected = {h: {} for h in H}
        for sym in syms:
            b = loader.load(sym)
            if b is None or not b.ok:
                continue
            for h, by_day in plain_outcomes(b, idx, study.stale_day, mask_fn(sym, b.d),
                                            study.start, study.end, short=name.endswith("high9"),
                                            fires=fires_fn(b) if fires_fn else None).items():
                for d, (n, w, s) in by_day.items():
                    e = expected[h].setdefault(d, [0, 0, 0.0])
                    e[0] += n; e[1] += w; e[2] += s
        total = 0
        for h in H:
            got = study.sig[name][h].by_date
            self.assertEqual(set(got), set(expected[h]), f"signal dates differ at h={h}")
            for d, (n, w, s) in expected[h].items():
                self.assertEqual(got[d][:2], [n, w], f"h={h} day={d}")
                self.assertAlmostEqual(got[d][2], s, places=9)
                total += n
        return total

    def test_random_walks(self):
        days = weekdays(1500)
        bars = {f"S{k}": random_walk(f"S{k}", days, seed=k) for k in range(30)}
        ld = FakeLoader(bars, days)
        uni = AllMembers(bars)
        st = Study(FakeSnapshot(ld.bars), uni, [DailyLow9()], horizons=H, cost_bps=5,
                   start="2000-01-01", loader=ld).run(progress=False)
        n = self.compare(st, ld, bars, uni.mask)
        self.assertGreater(n, 200)            # enough signals to make the comparison meaningful

    def test_random_walks_short_side(self):
        days = weekdays(1500)
        bars = {f"S{k}": random_walk(f"S{k}", days, seed=50 + k) for k in range(30)}
        for k, b in enumerate(bars.values()):
            if k % 3 == 0:
                b.div = {i: 0.2 for i in range(40, len(days), 63)}
        ld = FakeLoader(bars, days)
        uni = AllMembers(bars)
        st = Study(FakeSnapshot(ld.bars), uni, [DailyHigh9()], horizons=H, cost_bps=5,
                   start="2000-01-01", loader=ld).run(progress=False)
        self.assertGreater(self.compare(st, ld, bars, uni.mask, name="daily_high9"), 200)

    def test_real_snapshot_symbols(self):
        try:
            from bt.snapshot import Snapshot
            from bt.bars import Loader
            from bt.universe import SP500
            snap = Snapshot("latest")
        except FileNotFoundError:
            self.skipTest("no snapshot downloaded")
        ld, uni = Loader(snap), SP500(snap)
        syms = [s for s in uni.pool if snap.status(s) == "ok"][:25]
        st = Study(snap, uni, [DailyLow9()], horizons=H, cost_bps=5, loader=ld).run(symbols=syms, progress=False)
        n = self.compare(st, ld, syms, uni.mask)
        self.assertGreater(n, 500)

if __name__ == "__main__":
    unittest.main()
