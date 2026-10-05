"""Point-in-time universes: which symbols were eligible on each date.

A backtest that picks today's index members (or today's most liquid stocks) and tests
them over the past is quietly looking ahead: it only contains companies that survived.
Every universe here answers `is_member(sym, day)` using only information available on
that day.

  SP500      Historical S&P 500 membership (fja05680/sp500, from 1996-01-02).
             Before the first row the earliest list is used and those dates are
             flagged `backfilled` — survivorship-biased, reported separately.
  LiquidTopN Top-N stocks by trailing 63-day average dollar volume, re-ranked at each
             month end from data up to that day and applied to the following month.
             Ranked among symbols the snapshot has data for — with free data that is
             survivors only, which the report states.
"""
import bisect, csv, io, json, re
from datetime import date

DATA_START = date(1989, 1, 3).toordinal()     # first trading day in snapshots

SAFE_SYMBOL = re.compile(r"[A-Z]{1,5}([.-][A-Z])?")
NOT_COMMON = re.compile(r"\b(warrants?|rights?|units?|preferred|notes?|debentures?|depositary shares? representing)\b",
                        re.I)

def sp500_rows(snapshot):
    """[(date, frozenset(tickers)), ...] sorted by date."""
    text = (snapshot.dir / "universe" / "sp500_history.csv").read_text(encoding="utf-8")
    rows = []
    for r in csv.DictReader(io.StringIO(text)):
        d = date.fromisoformat(r["date"])
        rows.append((d.toordinal(), frozenset(t.strip() for t in r["tickers"].split(",") if t.strip())))
    rows.sort()
    return rows

def sp500_all_tickers(snapshot):
    out = set()
    for _, ts in sp500_rows(snapshot):
        out |= ts
    return sorted(out)

def listing_tickers(snapshot):
    """Current NASDAQ + NYSE common stocks (survivors by construction)."""
    out = set()
    for name in ("nasdaq", "nyse"):
        p = snapshot.dir / "universe" / f"listing_{name}.json"
        if not p.exists():
            continue
        for r in json.loads(p.read_text(encoding="utf-8")):
            sym = (r.get("symbol") or "").strip()
            if SAFE_SYMBOL.fullmatch(sym) and not NOT_COMMON.search(r.get("name") or ""):
                out.add(sym)
    return sorted(out)

class SP500:
    name = "sp500-pit"

    def __init__(self, snapshot):
        self.rows = sp500_rows(snapshot)
        self.days = [d for d, _ in self.rows]
        self.first_day = self.days[0]
        self.pool = sorted(set().union(*(ts for _, ts in self.rows)))
        # membership intervals [start, end) per symbol; first-list members start at -inf (backfill)
        self.intervals, open_at = {}, {}
        prev = frozenset()
        for k, (day, ts) in enumerate(self.rows):
            for s in ts - prev:
                open_at[s] = day if k else float("-inf")
            for s in prev - ts:
                self.intervals.setdefault(s, []).append((open_at.pop(s), day))
            prev = ts
        for s, start in open_at.items():
            self.intervals.setdefault(s, []).append((start, float("inf")))
        self.mismatched = set()

    MISMATCH_DAYS = 31

    def series_matches(self, sym, first_bar):
        """A company in the index on day D was listed by D, so its price series must start
        by then (or by the start of our data). A series that only begins well after a
        membership interval starts belongs to a later holder of the ticker; that interval
        is dropped. Returns the intervals that remain."""
        keep = []
        for start, end in self.intervals.get(sym, []):
            eff = max(start, self.first_day, DATA_START)
            if first_bar <= eff + self.MISMATCH_DAYS:
                keep.append((start, end))
            else:
                self.mismatched.add(sym)
        return keep

    def mask(self, sym, days):
        """[is_member(sym, d) for d in days], days ascending — one pass."""
        iv = self.series_matches(sym, days[0]) if len(days) else []
        out, j = [], 0
        for d in days:
            while j < len(iv) and d >= iv[j][1]:
                j += 1
            out.append(j < len(iv) and iv[j][0] <= d < iv[j][1])
        return out

    def members(self, day):
        i = bisect.bisect_right(self.days, day) - 1
        return self.rows[max(i, 0)][1]

    def is_member(self, sym, day):
        return sym in self.members(day)

    def backfilled(self, day):
        return day < self.first_day

    def describe(self):
        return (f"S&P 500 point-in-time membership from {date.fromordinal(self.first_day)}; "
                f"earlier dates use that first list (survivorship-biased, flagged). Membership is "
                f"ignored where the price series starts after the member joined (ticker reused).")

class LiquidTopN:

    def __init__(self, membership, n, pool, skip=0):
        self.n, self.skip = n, skip
        self.membership = membership         # {month_key: frozenset(syms)}, applies to that month
        self.pool = pool
        self.name = "liquid-top-n" if not skip else f"liquid-ranks-{skip + 1}-{skip + n}"

    @staticmethod
    def month_key(day):
        d = date.fromordinal(day)
        return d.year * 12 + d.month - 1

    @classmethod
    def build(cls, bars_by_sym, n=1000, lookback=63, min_bars=63, skip=0):
        ranks, pool = cls.rank(bars_by_sym, lookback, min_bars)
        return cls.from_ranks(ranks, pool, n, skip)

    @classmethod
    def from_ranks(cls, ranks, pool, n, skip=0):
        """Members = ranks skip+1 .. skip+n of each month's ranking."""
        membership = {k: frozenset(s for _, s in v[skip:skip + n]) for k, v in ranks.items()}
        u = cls(membership, n, sorted(set().union(*membership.values())) if membership else [], skip)
        u.ranked_among = len(pool)
        return u

    @classmethod
    def rank(cls, bars_by_sym, lookback=63, min_bars=63):
        """{month_key: [(avg dollar volume, sym), ...] best first}, ranked at every month
        end from bars up to that day and applied to the following month.

        bars_by_sym: iterable of (sym, Bars). Streams symbols so only one is in memory.
        """
        ranks = {}                            # month_key -> [(dollar_vol, sym)]
        pool = []
        for sym, b in bars_by_sym:
            pool.append(sym)
            dv = [b.c[i] * b.v[i] for i in range(len(b))]
            run = 0.0
            for i in range(len(b)):
                run += dv[i]
                if i >= lookback:
                    run -= dv[i - lookback]
                last_of_month = i + 1 == len(b) or cls.month_key(b.d[i + 1]) != cls.month_key(b.d[i])
                if last_of_month and i + 1 >= min_bars:
                    # ranked at this month end, applies to the NEXT month
                    ranks.setdefault(cls.month_key(b.d[i]) + 1, []).append((run / min(lookback, i + 1), sym))
        return {k: sorted(v, reverse=True) for k, v in ranks.items()}, pool

    def mask(self, sym, days):
        return [sym in self.membership.get(self.month_key(d), ()) for d in days]

    def members(self, day):
        return self.membership.get(self.month_key(day), frozenset())

    def is_member(self, sym, day):
        return sym in self.members(day)

    def backfilled(self, day):
        return False

    def describe(self):
        band = f"Top {self.n}" if not self.skip else f"Ranks {self.skip + 1}-{self.skip + self.n}"
        return (f"{band} by trailing 63-day average dollar volume, re-ranked monthly from data "
                f"available at each month end; ranked among {getattr(self, 'ranked_among', len(self.pool)):,} "
                f"symbols with data (survivors only with free data); {len(self.pool):,} were ever members.")

# closed-end funds trade like stocks (Yahoo calls them EQUITY) but are not operating companies
CEF_NAME = re.compile(r"\bfund\b|\bincome (strategies )?trust\b|\bmuni|tax-managed|closed[- ]end", re.I)
CEF_SPONSOR = re.compile(r"^(the )?(blackrock|eaton vance|nuveen|pimco|gabelli|cohen & steers|royce|kayne anderson|"
                         r"doubleline|adams|tekla|calamos|virtus|western asset|abrdn|allspring|liberty all-star|"
                         r"tri-continental|general american)\b", re.I)

def current_market_caps(snapshot):
    """{symbol: (market cap, name)} for common stocks in the snapshot's NASDAQ/NYSE listing
    files (market caps as of the listing download)."""
    out = {}
    for name in ("nasdaq", "nyse"):
        p = snapshot.dir / "universe" / f"listing_{name}.json"
        if not p.exists():
            continue
        for r in json.loads(p.read_text(encoding="utf-8")):
            sym, nm = (r.get("symbol") or "").strip(), r.get("name") or ""
            if not SAFE_SYMBOL.fullmatch(sym) or NOT_COMMON.search(nm):
                continue
            try:
                cap = float(str(r.get("marketCap") or "0").replace(",", "").replace("$", "") or 0)
            except ValueError:
                continue
            if cap > out.get(sym, (0,))[0]:
                out[sym] = (cap, nm)
    return out

class CapNow:
    """Every company worth at least `min_cap` TODAY (snapshot listing date), tested over its
    whole price history. Chosen for simplicity to drop obscure names; because membership uses
    today's size, it favours companies that grew or survived (results lean optimistic)."""
    name = "cap1b-now"

    def __init__(self, snapshot, min_cap=1e9):
        self.min_cap = min_cap
        caps = current_market_caps(snapshot)
        self.funds_excluded = sorted(s for s, (c, nm) in caps.items()
                                     if c >= min_cap and (CEF_NAME.search(nm) or (CEF_SPONSOR.search(nm) and re.search(r"\btrust\b", nm, re.I))))
        fund = set(self.funds_excluded)
        self.pool = sorted(s for s, (c, _) in caps.items() if c >= min_cap and s not in fund)
        self._members = frozenset(self.pool)
        self.as_of = snapshot.manifest.get("universe_fetched", "")[:10]

    def mask(self, sym, days):
        return [sym in self._members] * len(days)

    def members(self, day):
        return self._members

    def is_member(self, sym, day):
        return sym in self._members

    def backfilled(self, day):
        return False

    def describe(self):
        return (f"{len(self.pool):,} companies with market cap of at least ${self.min_cap / 1e9:g}B as of {self.as_of} "
                f"(common stocks; {len(self.funds_excluded)} closed-end funds excluded), each tested over its full "
                f"history. Uses TODAY's size, so it favours companies that grew or survived — results lean optimistic.")
