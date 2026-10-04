"""Signal study: what happened after every signal, compared with entering at random.

For each symbol the strategy is streamed bar by bar (it cannot see ahead). On every bar
where the symbol is in the universe, the framework measures the outcome of a
hypothetical trade — once for the "random entry" population, and again, identically,
whenever the strategy fired. Same trade rule, same costs, same days: the only thing
that differs between the signal set and the base set is the signal.

Trade rule (the fill model), for a signal at the close of bar i and holding h bars:
    entry  open of bar i+1            (decided after i's close, so never filled at it)
    exit   close of bar i+h           (a time exit fixed in advance — no peeking)
    long   (exit * (1 - cost) + dividends with ex-date in (i+1, i+h])
           / (entry * (1 + cost)) - 1        i.e. cash received / cash paid - 1
    short  (entry * (1 - cost) - exit * (1 + cost) - those dividends) / entry
           — sell at the open, buy back at the close, pay the dividends; per $ shorted
    win    return > 0
    excess long: return - benchmark; short: return + benchmark (vs. shorting the market)
A strategy declares `direction = "short"` to be measured as a short (default long), and
is compared with random SHORT entries.
Skipped: no bar within MAX_ENTRY_GAP trading days after the signal (halted / delisted).
If the series ends early (delisted), the trade exits at the last close and is counted.
If the window runs past the end of the data, the outcome is unknown and not counted.
"""
import time
from datetime import date

from .bars import Loader, iso
from . import regimes as regime_defs
from .stats import DateGroups, summarize, same_day_edge_diff
from .signals import SMA

MAX_ENTRY_GAP = 5          # trading days
ENDED_IF_STALE = 10        # a series whose last bar is this many trading days before the
                           # snapshot end is treated as ended (delisted) rather than current

class Bar:
    """The single bar a strategy sees. One object is reused per symbol."""
    __slots__ = ("sym", "day", "open", "high", "low", "close", "volume", "week_end")

class Benchmark:
    """Total-return benchmark over the same holding window as a trade.

    SPY (with its dividends) from its first bar; before that the S&P 500 total-return
    index, which has no real opens — entry uses the prior close (flagged as a proxy)."""

    def __init__(self, loader):
        self.spy = loader.load("SPY")
        self.tr = loader.load("^SP500TR")
        self.spy_pos = {d: i for i, d in enumerate(self.spy.d)}
        self.tr_pos = {d: i for i, d in enumerate(self.tr.d)}
        self.spy_cum = _cumdiv(self.spy)
        self.spy_first = self.spy.d[0]
        self.proxy_used = 0

    def ret(self, entry_day, exit_day):
        if entry_day > self.spy_first:
            e, x = self.spy_pos.get(entry_day), self.spy_pos.get(exit_day)
            if e is not None and x is not None:
                s = self.spy
                return (s.c[x] + self.spy_cum[x] - self.spy_cum[e]) / s.o[e] - 1
        e, x = self.tr_pos.get(entry_day), self.tr_pos.get(exit_day)
        if e is None or x is None or e == 0:
            return None
        self.proxy_used += 1
        return self.tr.c[x] / self.tr.c[e - 1] - 1

def _cumdiv(b):
    cum, run = [0.0] * len(b), 0.0
    for i in range(len(b)):
        run += b.div.get(i, 0.0)
        cum[i] = run
    return cum

class Study:
    def __init__(self, snapshot, universe, strategies, horizons=(5, 10, 20, 60), cost_bps=5.0,
                 start="1990-01-01", end=None, holdout_from=None, loader=None, regimes=("sma200",)):
        self.snap, self.universe, self.strategies = snapshot, universe, strategies
        self.H = tuple(horizons)
        self.cost = cost_bps / 1e4
        self.loader = loader or Loader(snapshot)
        self.cal = self.loader.cal
        self.start = date.fromisoformat(start).toordinal()
        self.end = date.fromisoformat(end).toordinal() if end else self.cal.days[-1]
        self.holdout = date.fromisoformat(holdout_from).toordinal() if holdout_from else None
        self.bench = Benchmark(self.loader)
        self.regimes = regime_defs.load(self.loader, regimes)
        self.stale_day = self.cal.stale_cutoff(ENDED_IF_STALE)

    def _canary(self, pool):
        """Strategies with a vectorised prepare(bars) hook see the whole series, so they must
        pass the look-ahead canary before their results are accepted."""
        from .canary import check
        for s in self.strategies:
            if not hasattr(s, "prepare"):
                continue
            tested = 0
            for sym in pool:
                b = self.loader.load(sym) if self.snap.status(sym) == "ok" else None
                if b is None or not b.ok or len(b) < 50:
                    continue
                problems = check(s, b, self.cal, cuts=10)
                if problems:
                    raise RuntimeError(f"{s.name} failed the look-ahead canary: {problems[0]}")
                tested += 1
                if tested >= 5:
                    break

    def run(self, symbols=None, progress=True):
        t0 = time.time()
        self._canary(symbols or self.universe.pool)
        H, cost, cal = self.H, self.cost, self.cal
        base = {"long": {h: DateGroups() for h in H}, "short": {h: DateGroups() for h in H}}
        direction = {s.name: getattr(s, "direction", "long") for s in self.strategies}
        need_short = "short" in direction.values()
        sig = {s.name: {h: DateGroups() for h in H} for s in self.strategies}
        events = {s.name: [] for s in self.strategies}
        covered, excluded, no_data = {}, {}, []
        counts = {"signals_fired": {s.name: 0 for s in self.strategies}, "skipped_no_entry": 0,
                  "ended_early_exits": 0, "unresolved": 0, "benchmark_missing": 0}
        pool = symbols or self.universe.pool
        for k, sym in enumerate(pool, 1):
            b = self.loader.load(sym) if self.snap.status(sym) == "ok" else None
            if b is None:
                no_data.append(sym); continue
            if not b.ok:
                excluded[sym] = b.errors; continue
            n = len(b)
            mask = self.universe.mask(sym, b.d)
            cum = _cumdiv(b)
            ended = b.d[-1] < self.stale_day
            states = [(s, s.prepare(b) if hasattr(s, 'prepare') else s.new_state()) for s in self.strategies]
            bar = Bar(); bar.sym = sym
            for i in range(n):
                d = b.d[i]
                bar.day, bar.open, bar.high, bar.low, bar.close, bar.volume = d, b.o[i], b.h[i], b.l[i], b.c[i], b.v[i]
                bar.week_end = cal.is_week_end(d)
                fired = [s.name for s, st in states if s.on_bar(st, bar)]
                if not mask[i] or d < self.start or d > self.end or (self.holdout and d >= self.holdout):
                    continue
                covered[d] = covered.get(d, 0) + 1
                for name in fired:
                    counts["signals_fired"][name] += 1
                # entry
                e = i + 1
                if e >= n or d not in cal or b.d[e] not in cal or cal.index(b.d[e]) - cal.index(d) > MAX_ENTRY_GAP:
                    if fired:
                        counts["skipped_no_entry"] += len(fired)
                    continue
                entry = b.o[e]
                for h in H:
                    x = i + h
                    flag = ""
                    if x >= n:
                        if ended and n - 1 >= e:
                            x, flag = n - 1, "ended"
                        else:
                            if fired and h == H[-1]:
                                counts["unresolved"] += len(fired)
                            continue
                    if self.holdout and b.d[x] >= self.holdout:
                        continue
                    divs = cum[x] - cum[e]
                    net = (b.c[x] * (1 - cost) + divs) / (entry * (1 + cost)) - 1
                    br = self.bench.ret(b.d[e], b.d[x])
                    if br is None:
                        counts["benchmark_missing"] += 1
                        br = 0.0
                    out = {"long": (net > 0, net, net - br)}
                    base["long"][h].add(d, *out["long"])
                    if need_short:
                        snet = (entry * (1 - cost) - b.c[x] * (1 + cost) - divs) / entry
                        out["short"] = (snet > 0, snet, snet + br)
                        base["short"][h].add(d, *out["short"])
                    for name in fired:
                        win, r, exc = out[direction[name]]
                        sig[name][h].add(d, win, r, exc)
                        if h == H[-1]:
                            events[name].append((sym, d, r, exc))
                            if flag == "ended":
                                counts["ended_early_exits"] += 1
            if progress and k % 200 == 0:
                print(f"    {k}/{len(pool)} symbols  {time.time() - t0:.0f}s", flush=True)
        self.base_by_dir, self.direction = base, direction
        self.base = base["long"]          # long base, kept as the default view
        self.sig, self.events = sig, events
        self.covered, self.excluded, self.no_data, self.counts = covered, excluded, no_data, counts
        self.elapsed = time.time() - t0
        return self

    # ---------- reporting ----------
    def coverage_by_year(self):
        """Share of point-in-time members that had usable data, averaged per year."""
        out = {}
        for d in self.cal.days:
            if d < self.start or d > self.end:
                continue
            total = len(self.universe.members(d))
            if total:
                y = date.fromordinal(d).year
                a = out.setdefault(y, [0, 0])
                a[0] += self.covered.get(d, 0); a[1] += total
        return {y: round(a[0] / a[1], 3) for y, a in sorted(out.items())}

    def results(self, B=2000, level=0.95):
        u = self.universe
        res = {"universe": u.name, "universe_note": u.describe(),
               "period": [iso(self.start), iso(self.end)],
               "holdout_from": iso(self.holdout) if self.holdout else None,
               "horizons": list(self.H), "cost_bps_per_side": self.cost * 1e4,
               "coverage_by_year": self.coverage_by_year(),
               "symbols_no_data": len(self.no_data), "symbols_excluded": self.excluded,
               "ticker_mismatch_symbols": sorted(getattr(u, "mismatched", ())),
               "counts": self.counts, "benchmark_proxy_windows": self.bench.proxy_used,
               "strategies": {}}
        backfilled = getattr(u, "backfilled", lambda d: False)
        for s in self.strategies:
            r = {"description": s.description, "direction": self.direction[s.name], "horizons": {}}
            for h in self.H:
                g, base = self.sig[s.name][h], self.base_by_dir[self.direction[s.name]][h]
                cut = lambda keep: (g.subset(keep), base.subset(keep))
                pit_s, pit_b = cut(lambda d: not backfilled(d))
                bf_s, bf_b = cut(backfilled)
                reg = {}
                for rname, is_bear in self.regimes.items():
                    bear_s, bear_b = cut(lambda d, m=is_bear: m.get(d) is True)
                    bull_s, bull_b = cut(lambda d, m=is_bear: m.get(d) is False)
                    reg[rname] = {"definition": regime_defs.DEFINITIONS[rname][0],
                                  "bear": summarize(bear_s, bear_b, B=B, level=level),
                                  "bull": summarize(bull_s, bull_b, B=B, level=level),
                                  "bear_minus_bull_same_day": same_day_edge_diff(bear_s, bear_b, bull_s, bull_b, B=B)}
                years = {}
                for y in sorted({date.fromordinal(d).year for d in g.by_date}):
                    ys, yb = cut(lambda d, y=y: date.fromordinal(d).year == y)
                    years[y] = summarize(ys, yb, B=200, level=level)
                r["horizons"][h] = {
                    "all": summarize(g, base, B=B, level=level),
                    "point_in_time": summarize(pit_s, pit_b, B=B, level=level) if bf_s.by_date else None,
                    "backfilled": summarize(bf_s, bf_b, B=B, level=level) if bf_s.by_date else None,
                    "regimes": reg,
                    "by_year": years,
                }
            res["strategies"][s.name] = r
        return res
