"""Ensembles: combine indicator conditions into one strategy.

A *component* answers one yes/no question at each bar's close ("did a TD buy setup
complete?", "is RSI(2) below 10?", "is the close above its 200-day average?"). It is
streaming like every bt indicator: fed one bar at a time, keeping its own history.

An *ensemble* combines components with a rule and becomes an ordinary bt strategy, so
it is studied, simulated, canary-checked and reported exactly like any other:

    rule      "all" | "any" | k (at least k components true)
    within    a component counts as true if it was true on any of the last `within` bars
              (1 = must be true on the same bar). Lets indicators that rarely coincide on
              the exact same day confirm each other.
    anchor    optional component name that must be true ON the current bar — e.g. "the
              low-9 completes today, with RSI oversold at some point in the last 3 bars"
    fires     on the bar the combination becomes true (not again while it stays true)

Ensembles are built from plain specs so new ones need no code:

    {"name": "low9_rsi2", "description": "...", "direction": "long",
     "rule": "all", "within": 1, "anchor": "td",
     "components": [{"id": "td",  "type": "td_setup",  "side": "buy", "count": 9},
                    {"id": "rsi", "type": "rsi_below", "n": 2, "level": 10}]}

Adding an indicator = one Component subclass registered in COMPONENTS.
"""
from collections import deque

from .signals import RSI, SMA, TDSetup, WeeklyTDSetup

class Component:
    """Subclasses define new_state() and update(state, bar) -> bool."""
    type = None

    def __init__(self, id=None, **params):
        self.id = id or self.type
        self.params = params

    def describe(self):
        return f"{self.type}({', '.join(f'{k}={v}' for k, v in self.params.items())})"

class TDSetupComplete(Component):
    """Daily TD setup count equals `count` on this bar (count=9: the setup completes)."""
    type = "td_setup"

    def __init__(self, id=None, side="buy", count=9):
        super().__init__(id, side=side, count=count)
        self.side, self.count = side, count

    def new_state(self):
        return TDSetup(self.side)

    def update(self, st, bar):
        return st.update(bar.close) == self.count

class TDSetupAtLeast(Component):
    """Daily TD setup count is `count` or more (in an active or extended setup)."""
    type = "td_setup_at_least"

    def __init__(self, id=None, side="buy", count=9):
        super().__init__(id, side=side, count=count)
        self.side, self.count = side, count

    def new_state(self):
        return TDSetup(self.side)

    def update(self, st, bar):
        return st.update(bar.close) >= self.count

class WeeklyTDAtLeast(Component):
    """Weekly TD setup count (as of this close, as a chart shows it mid-week) >= count."""
    type = "weekly_td_at_least"

    def __init__(self, id=None, side="buy", count=9):
        super().__init__(id, side=side, count=count)
        self.side, self.count = side, count

    def new_state(self):
        return WeeklyTDSetup(self.side)

    def update(self, st, bar):
        st.update(bar.close, bar.week_end)
        return st.provisional >= self.count

class RSIBelow(Component):
    """Wilder RSI(n) closes below `level` (False until RSI has warmed up)."""
    type = "rsi_below"

    def __init__(self, id=None, n=14, level=30):
        super().__init__(id, n=n, level=level)
        self.n, self.level = n, level

    def new_state(self):
        return RSI(self.n)

    def update(self, st, bar):
        v = st.update(bar.close)
        return v is not None and v < self.level

class RSIAbove(Component):
    """Wilder RSI(n) closes above `level`."""
    type = "rsi_above"

    def __init__(self, id=None, n=14, level=70):
        super().__init__(id, n=n, level=level)
        self.n, self.level = n, level

    def new_state(self):
        return RSI(self.n)

    def update(self, st, bar):
        v = st.update(bar.close)
        return v is not None and v > self.level

class CloseAboveSMA(Component):
    """Close is above its own n-day simple average (False until warmed up)."""
    type = "close_above_sma"

    def __init__(self, id=None, n=200):
        super().__init__(id, n=n)
        self.n = n

    def new_state(self):
        return SMA(self.n)

    def update(self, st, bar):
        m = st.update(bar.close)
        return m is not None and bar.close > m

class CloseBelowSMA(Component):
    """Close is below its own n-day simple average."""
    type = "close_below_sma"

    def __init__(self, id=None, n=200):
        super().__init__(id, n=n)
        self.n = n

    def new_state(self):
        return SMA(self.n)

    def update(self, st, bar):
        m = st.update(bar.close)
        return m is not None and bar.close < m

class WeeklyTDSetupComplete(Component):
    """A finished week completes the weekly TD setup: on the week's last bar the committed
    weekly count reaches `count` (same rule as the WeeklyLow9 strategy)."""
    type = "weekly_td_setup"

    def __init__(self, id=None, side="buy", count=9):
        super().__init__(id, side=side, count=count)
        self.side, self.count = side, count

    def new_state(self):
        return WeeklyTDSetup(self.side)

    def update(self, st, bar):
        before = st.weekly
        after = st.update(bar.close, bar.week_end)
        return bool(bar.week_end) and after == self.count and before != self.count

class _DivergenceSeries:
    """Bullish RSI divergence on one series of bars, detected only when it is knowable.

    swing low   bar p whose low is below each of the `pivot` bars before it and at or below
                each of the `pivot` bars after it — confirmed `pivot` bars later, never earlier
    divergence  at the current bar t: low[t] is the lowest of the last pivot+1 bars (a fresh
                low), the most recent confirmed swing low p with min_sep <= t-p <= max_sep has
                low[t] < low[p] (price lower low) and RSI[t] > RSI[p] (RSI higher low)
    """
    __slots__ = ("rsi", "pivot", "min_sep", "max_sep", "lows", "rsis", "t", "pivots", "since", "window")

    def __init__(self, n, pivot, min_sep, max_sep, window):
        self.rsi = RSI(n)
        self.pivot, self.min_sep, self.max_sep, self.window = pivot, min_sep, max_sep, window
        keep = max_sep + 2 * pivot + 2
        self.lows, self.rsis = deque(maxlen=keep), deque(maxlen=keep)
        self.t = -1
        self.pivots = deque()               # (bar index, low, rsi) of confirmed swing lows, oldest first
        self.since = None                   # bars since the last divergence

    def _at(self, buf, i):
        """Value at absolute bar index i (must still be buffered)."""
        return buf[len(buf) - 1 - (self.t - i)]

    def update(self, low, close):
        self.t += 1
        self.lows.append(low)
        self.rsis.append(self.rsi.update(close))
        t, k = self.t, self.pivot
        # confirm the bar k back as a swing low, now that k bars after it exist
        p = t - k
        if p - k >= 0:
            lp = self._at(self.lows, p)
            before = [self._at(self.lows, j) for j in range(p - k, p)]
            after = [self._at(self.lows, j) for j in range(p + 1, t + 1)]
            if lp < min(before) and lp <= min(after) and self._at(self.rsis, p) is not None:
                self.pivots.append((p, lp, self._at(self.rsis, p)))
        while self.pivots and t - self.pivots[0][0] > self.max_sep:
            self.pivots.popleft()
        div = False
        r_now = self.rsis[-1]
        if r_now is not None and t >= k and low <= min(self._at(self.lows, j) for j in range(t - k, t)):
            for pi, pl, pr in reversed(self.pivots):
                if t - pi < self.min_sep:
                    continue
                div = low < pl and r_now > pr      # the most recent eligible swing low decides
                break
        if div:
            self.since = 0
        elif self.since is not None:
            self.since += 1
        return self.since is not None and self.since < self.window

class RSIBullishDivergence(Component):
    """Bullish RSI divergence on daily or weekly bars (see _DivergenceSeries). `window` (in bars
    of that timeframe) keeps it true for that many bars after the divergence bar. Weekly bars are
    finished weeks: the week's lowest low and last close, evaluated on its last trading day."""
    type = "rsi_bull_divergence"

    def __init__(self, id=None, timeframe="daily", n=14, pivot=2, min_sep=5, max_sep=60, window=1):
        if timeframe not in ("daily", "weekly"):
            raise ValueError("timeframe must be 'daily' or 'weekly'")
        super().__init__(id, timeframe=timeframe, n=n, pivot=pivot, min_sep=min_sep, max_sep=max_sep, window=window)
        self.timeframe, self.n, self.pivot = timeframe, n, pivot
        self.min_sep, self.max_sep, self.window = min_sep, max_sep, window

    def new_state(self):
        return {"s": _DivergenceSeries(self.n, self.pivot, self.min_sep, self.max_sep, self.window),
                "wlow": None, "last": False}

    def update(self, st, bar):
        if self.timeframe == "daily":
            return st["s"].update(bar.low, bar.close)
        st["wlow"] = bar.low if st["wlow"] is None else min(st["wlow"], bar.low)
        if not bar.week_end:
            return False                   # weekly divergence exists only on a finished week
        res = st["s"].update(st["wlow"], bar.close)
        st["wlow"] = None
        return res

class Not(Component):
    """True when the wrapped component is false (spec: "not": true)."""

    def __init__(self, inner):
        self.inner, self.id, self.type, self.params = inner, inner.id, f"not_{inner.type}", inner.params

    def describe(self):
        return f"NOT {self.inner.describe()}"

    def new_state(self):
        return self.inner.new_state()

    def update(self, st, bar):
        return not self.inner.update(st, bar)

COMPONENTS = {c.type: c for c in (TDSetupComplete, TDSetupAtLeast, WeeklyTDAtLeast, RSIBelow, RSIAbove,
                                  CloseAboveSMA, CloseBelowSMA, WeeklyTDSetupComplete, RSIBullishDivergence)}

def component(spec):
    spec = dict(spec)
    kind = spec.pop("type")
    negate = spec.pop("not", False)
    if kind not in COMPONENTS:
        raise ValueError(f"unknown component type {kind!r}; known: {', '.join(sorted(COMPONENTS))}")
    c = COMPONENTS[kind](**spec)
    return Not(c) if negate else c

class Ensemble:
    """A bt strategy made of components. See the module docstring for the rules."""

    def __init__(self, name, components, rule="all", within=1, anchor=None, direction="long",
                 description=None):
        if not components:
            raise ValueError("an ensemble needs at least one component")
        ids = [c.id for c in components]
        if len(set(ids)) != len(ids):
            raise ValueError(f"component ids must be unique: {ids}")
        if anchor is not None and anchor not in ids:
            raise ValueError(f"anchor {anchor!r} is not one of {ids}")
        if not (rule in ("all", "any") or (isinstance(rule, int) and 1 <= rule <= len(components))):
            raise ValueError("rule must be 'all', 'any' or an int between 1 and the number of components")
        if within < 1:
            raise ValueError("within must be >= 1")
        self.name, self.components, self.rule, self.within = name, components, rule, within
        self.anchor = ids.index(anchor) if anchor is not None else None
        self.direction = direction
        self.description = description or self._describe()

    @classmethod
    def from_spec(cls, spec):
        return cls(spec["name"], [component(c) for c in spec["components"]], rule=spec.get("rule", "all"),
                   within=spec.get("within", 1), anchor=spec.get("anchor"), direction=spec.get("direction", "long"),
                   description=spec.get("description"))

    def _describe(self):
        joiner = {"all": " AND ", "any": " OR "}.get(self.rule, f" ({self.rule} of {len(self.components)}) ")
        parts = joiner.join(c.describe() for c in self.components)
        win = f" within {self.within} bars" if self.within > 1 else ""
        anc = f", anchored on {self.components[self.anchor].id}" if self.anchor is not None else ""
        return f"{parts}{win}{anc}"

    # ---- strategy interface ----
    def new_state(self):
        # per component: its own state + the bars since it was last true
        return {"states": [c.new_state() for c in self.components],
                "since": [None] * len(self.components), "was": False}

    def on_bar(self, st, bar):
        hits = 0
        now_anchor = True
        for j, c in enumerate(self.components):
            if c.update(st["states"][j], bar):
                st["since"][j] = 0
            elif st["since"][j] is not None:
                st["since"][j] += 1
            recent = st["since"][j] is not None and st["since"][j] < self.within
            hits += recent
            if j == self.anchor:
                now_anchor = st["since"][j] == 0
        need = len(self.components) if self.rule == "all" else 1 if self.rule == "any" else self.rule
        on = hits >= need and now_anchor
        fired = on and not st["was"]
        st["was"] = on
        return fired

    def conditions(self, st):
        """Which components counted as true on the last bar (for diagnostics)."""
        return [s is not None and s < self.within for s in st["since"]]
