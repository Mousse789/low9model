"""Bars: one symbol's validated daily history, and the trading calendar.

Prices are split-adjusted (what a chart shows). Dividends are kept separately as cash
amounts on their ex-dates, so returns are computed as (exit + dividends) / entry - 1 —
exactly what a holder receives, with no back-adjusted price series involved.

Every repair made while loading is counted in `Bars.issues`, and anything that makes
the series untrustworthy is listed in `Bars.errors` (such symbols are excluded from
studies, and the exclusion is reported).
"""
import bisect, json
from array import array
from datetime import date, datetime, timezone

DAY = 86400

def to_day(ts, gmtoffset):
    """Yahoo daily timestamps are the session open in exchange time; shift into that
    zone before taking the calendar date."""
    return datetime.fromtimestamp(ts + gmtoffset, tz=timezone.utc).date().toordinal()

def iso(day):
    return date.fromordinal(day).isoformat()

class Bars:
    __slots__ = ("sym", "d", "o", "h", "l", "c", "v", "div", "splits", "issues", "errors", "flags")

    def __init__(self, sym):
        self.sym = sym
        self.d, self.o, self.h, self.l, self.c, self.v = [], [], [], [], [], []
        self.div = {}          # bar index -> cash dividend per share (split-adjusted), paid to holders at prior close
        self.splits = []       # [(bar index, ratio)]
        self.issues = {}       # repair counters
        self.errors = []       # reasons this series should not be trusted
        self.flags = []        # notable but not disqualifying, e.g. [("big_move", day, ret)]

    def __len__(self):
        return len(self.d)

    def index_on_or_after(self, day):
        return bisect.bisect_left(self.d, day)

    def _count(self, key, n=1):
        self.issues[key] = self.issues.get(key, 0) + n

    @property
    def ok(self):
        return not self.errors

STOCK_TYPES = frozenset({"EQUITY"})
SPIKE_UP, SPIKE_BACK = 1.8, 0.6          # +80% then -40% next day (or the mirror image)
MAX_SPIKES = 3                           # this many one-day spike-and-reverts = corrupted series

def parse_chart(sym, j, fetched_iso=None, allowed_types=None):
    """Raw Yahoo chart JSON -> validated Bars. `allowed_types` restricts the instrument type
    (stock universes pass STOCK_TYPES: an old index ticker that now belongs to an ETF or a
    mutual fund must not stand in for the company)."""
    b = Bars(sym)
    res = j["chart"]["result"][0]
    meta = res.get("meta", {})
    itype = meta.get("instrumentType")
    if allowed_types is not None and itype not in allowed_types:
        b.errors.append(f"instrument type {itype} is not a stock (ticker likely reused)")
    ts = res.get("timestamp") or []
    if not ts:
        b.errors.append("no bars")
        return b
    q = res["indicators"]["quote"][0]
    adj = (res["indicators"].get("adjclose") or [{}])[0].get("adjclose") or [None] * len(ts)
    off = meta.get("gmtoffset", -18000)

    rows = {}
    for i, t in enumerate(ts):
        o, h, l, c = q["open"][i], q["high"][i], q["low"][i], q["close"][i]
        if None in (o, h, l, c):
            b._count("null_rows"); continue
        if min(o, h, l, c) <= 0:
            b._count("nonpositive_rows"); continue
        day = to_day(t, off)
        if day in rows:
            b._count("duplicate_dates")
        rows[day] = (o, h, l, c, q["volume"][i] or 0, adj[i])

    # drop a still-forming bar: fetched before today's regular session closed
    reg = (meta.get("currentTradingPeriod") or {}).get("regular") or {}
    if fetched_iso and reg.get("end") and rows:
        fetched = datetime.fromisoformat(fetched_iso).timestamp()
        last = max(rows)
        if last == to_day(reg["end"], off) and fetched < reg["end"]:
            del rows[last]
            b._count("partial_bar_dropped")

    adjs = []
    for day in sorted(rows):
        o, h, l, c, v, a = rows[day]
        hh, ll = max(h, o, c), min(l, o, c)
        if hh != h or ll != l:
            b._count("ohlc_repaired")
        b.d.append(day); b.o.append(o); b.h.append(hh); b.l.append(ll); b.c.append(c); b.v.append(float(v))
        adjs.append(a)
    if not b.d:
        b.errors.append("no valid bars")
        return b

    ev = res.get("events") or {}
    # dividends: attach to the bar on (or first after) the ex-date
    for e in sorted((ev.get("dividends") or {}).values(), key=lambda e: e["date"]):
        day = to_day(e["date"], off)
        i = b.index_on_or_after(day)
        if i >= len(b) or i == 0:
            b._count("dividends_outside_range"); continue
        if b.d[i] != day:
            b._count("dividend_shifted")
        b.div[i] = b.div.get(i, 0.0) + float(e["amount"])
        # cross-check the amount against the adjusted-close factor change on that bar
        if adjs[i] and adjs[i - 1]:
            f_prev, f_now = adjs[i - 1] / b.c[i - 1], adjs[i] / b.c[i]
            implied = b.c[i - 1] * (1.0 - f_prev / f_now) if f_now > 0 else None
            if implied is not None and abs(implied - b.div[i]) > max(0.05 * b.div[i], 0.005):
                b._count("dividend_mismatch")
                b.flags.append(("dividend_mismatch", b.d[i], round(b.div[i], 4), round(implied, 4)))
    for e in (ev.get("splits") or {}).values():
        i = b.index_on_or_after(to_day(e["date"], off))
        if 0 < i < len(b) and e.get("denominator"):
            b.splits.append((i, e["numerator"] / e["denominator"]))

    # a split the price series was NOT adjusted for shows up as a jump of ~the split ratio
    for i, ratio in b.splits:
        move = b.c[i] / b.c[i - 1]
        if ratio != 1 and abs(move * ratio - 1) < 0.15 and abs(move - 1) > 0.25:
            b.errors.append(f"unadjusted split on {iso(b.d[i])} (ratio {ratio:g}, price move {move:.2f}x)")
    # large single-day moves are kept but listed (real crashes happen; so do bad ticks)
    spikes = 0
    for i in range(1, len(b)):
        r = b.c[i] / b.c[i - 1] - 1
        if abs(r) > 0.5:
            b.flags.append(("big_move", b.d[i], round(r, 3)))
        if i + 1 < len(b):
            up, back = b.c[i] / b.c[i - 1], b.c[i + 1] / b.c[i]
            if (up > SPIKE_UP and back < SPIKE_BACK) or (up < 1 / SPIKE_UP and back > 1 / SPIKE_BACK):
                spikes += 1
    if spikes:
        b._count("spike_and_revert", spikes)
    if spikes >= MAX_SPIKES:
        b.errors.append(f"{spikes} one-day spike-and-revert prices (bad ticks)")
    if sum(1 for f in b.flags if f[0] == "dividend_mismatch") > 3:
        b.errors.append("dividends inconsistent with adjusted closes on >3 dates")
    zero_vol = sum(1 for x in b.v if x == 0)
    if zero_vol:
        b._count("zero_volume_days", zero_vol)
    return b

class Calendar:
    """Exchange trading days (from the S&P 500 index series)."""

    def __init__(self, days):
        self.days = list(days)
        self._pos = {d: i for i, d in enumerate(self.days)}
        wk = [date.fromordinal(d).isocalendar()[:2] for d in self.days]
        self.week_ends = {d for i, d in enumerate(self.days) if i + 1 < len(self.days) and wk[i + 1] != wk[i]}
        if self.days and date.fromordinal(self.days[-1]).weekday() == 4:
            self.week_ends.add(self.days[-1])

    def __contains__(self, day):
        return day in self._pos

    def index(self, day):
        return self._pos[day]

    def stale_cutoff(self, n):
        """A series whose last bar is before this day has ended (delisted / stale)."""
        return self.days[-1 - n] if len(self.days) > n else self.days[0]

    def is_week_end(self, day):
        """True if `day` is the last trading day of its ISO week. Exchange calendars are
        published in advance, so knowing this at the close is not look-ahead. For the
        final day in the data we only claim it on a Friday."""
        return day in self.week_ends

    def missing_between(self, bars):
        """Trading days the symbol has no bar for, between its first and last bar."""
        if not len(bars):
            return 0, 0
        lo, hi = self._pos.get(bars.d[0]), self._pos.get(bars.d[-1])
        if lo is None or hi is None:
            return 0, 0
        have = set(bars.d)
        missing, run, worst = 0, 0, 0
        for d in self.days[lo:hi + 1]:
            if d in have:
                run = 0
            else:
                missing += 1; run += 1; worst = max(worst, run)
        return missing, worst

class Loader:
    """Loads validated Bars from a snapshot, with a calendar check per symbol."""

    def __init__(self, snapshot):
        self.snap = snapshot
        self.cal = Calendar(self.load("^GSPC", check_calendar=False).d)

    def load(self, sym, check_calendar=True):
        j = self.snap.read_raw(sym)
        if j is None:
            return None
        from .snapshot import BENCHMARKS
        b = parse_chart(sym, j, self.snap.manifest["symbols"][sym].get("fetched"),
                        None if sym in BENCHMARKS else STOCK_TYPES)
        if check_calendar and b.ok:
            off_cal = sum(1 for d in b.d if d not in self.cal)
            if off_cal:
                b._count("bars_off_calendar", off_cal)
                if off_cal > 5:
                    b.errors.append(f"{off_cal} bars on non-trading days")
            missing, worst = self.cal.missing_between(b)
            if missing:
                b._count("missing_days", missing)
            if worst > 20:
                b.flags.append(("long_gap", worst))
        # compact storage: 8 bytes per value instead of a Python float object
        b.d = array("l", b.d)
        b.o, b.h, b.l, b.c, b.v = (array("d", x) for x in (b.o, b.h, b.l, b.c, b.v))
        return b

def check_snapshot(snap_id="latest"):
    """Validate every symbol in a snapshot; write check.json and print a summary."""
    from .snapshot import Snapshot
    snap = Snapshot(snap_id)
    ld = Loader(snap)
    totals, bad, flagged = {}, {}, {}
    syms = snap.symbols("ok")
    for k, sym in enumerate(syms, 1):
        try:
            b = ld.load(sym)
        except Exception as e:
            bad[sym] = [f"load failed: {e!r}"]; continue
        for key, n in b.issues.items():
            totals[key] = totals.get(key, 0) + n
        if b.errors:
            bad[sym] = b.errors
        big = [f for f in b.flags if f[0] in ("big_move", "long_gap")]
        if big:
            flagged[sym] = [[f[0], iso(f[1]) if f[0] == "big_move" else f[1]] + list(f[2:]) for f in big][:10]
        if k % 500 == 0:
            print(f"  checked {k}/{len(syms)}", flush=True)
    report = {"snapshot": snap.id, "fingerprint": snap.fingerprint(), "symbols_ok": len(syms),
              "excluded": bad, "repairs": totals, "flagged": flagged,
              "missing": snap.symbols("missing"), "fetch_errors": snap.symbols("error")}
    (snap.dir / "check.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    print(f"snapshot {snap.id} ({snap.fingerprint()}): {len(syms)} symbols with data, "
          f"{len(report['missing'])} not on Yahoo, {len(report['fetch_errors'])} fetch errors")
    print(f"  excluded as untrustworthy: {len(bad)}")
    for sym, errs in list(bad.items())[:15]:
        print(f"    {sym}: {'; '.join(errs)}")
    print("  repairs: " + ", ".join(f"{k}={v:,}" for k, v in sorted(totals.items())))
    print(f"  symbols with >50% one-day moves or long gaps (kept, listed in check.json): {len(flagged)}")
    return report
