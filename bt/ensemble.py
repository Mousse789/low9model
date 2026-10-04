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

COMPONENTS = {c.type: c for c in (TDSetupComplete, TDSetupAtLeast, WeeklyTDAtLeast, RSIBelow, RSIAbove,
                                  CloseAboveSMA, CloseBelowSMA)}

def component(spec):
    spec = dict(spec)
    kind = spec.pop("type")
    if kind not in COMPONENTS:
        raise ValueError(f"unknown component type {kind!r}; known: {', '.join(sorted(COMPONENTS))}")
    return COMPONENTS[kind](**spec)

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
