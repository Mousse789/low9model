"""Streaming indicators: each is fed one value per bar, in order, and keeps whatever
history it needs itself. Because they never receive an array, they cannot read ahead.
"""
from collections import deque

class TDSetup:
    """Tom DeMark's TD Setup count.

    Buy setup ("low 9"): a bearish price flip — close[t] < close[t-4] immediately after a
    bar with close[t-1] > close[t-5] — then consecutive bars with close < close 4 bars
    earlier. The count is 1 on the flip bar and the setup completes at 9; it keeps
    counting (10, 11, ...) while the condition holds and resets to 0 on the first bar
    that fails it. A new count needs a new flip. Sell setup ("high 9") mirrors this.

    The flip matters on equal closes (common before 2001, when prices moved in 1/8ths
    and 1/16ths): after a bar whose close equals the close 4 bars earlier, no count starts.
    """
    __slots__ = ("buy", "hist", "count")

    def __init__(self, side="buy"):
        if side not in ("buy", "sell"):
            raise ValueError(side)
        self.buy = side == "buy"
        self.hist = deque(maxlen=5)        # closes t-5 .. t-1
        self.count = 0

    def _next(self, close):
        h = self.hist
        if len(h) < 5:
            return 0
        if (close < h[1]) if self.buy else (close > h[1]):                 # vs close[t-4]
            if self.count > 0:
                return self.count + 1
            flip = (h[4] > h[0]) if self.buy else (h[4] < h[0])            # close[t-1] vs close[t-5]
            return 1 if flip else 0
        return 0

    def update(self, close):
        self.count = self._next(close)
        self.hist.append(close)
        return self.count

    def peek(self, close):
        """The count `close` would produce, without consuming it."""
        return self._next(close)

class WeeklyTDSetup:
    """TD Setup on weekly closes (last close of each ISO week), fed daily.

    `update(close, week_end)` commits a completed week only on its last trading day.
    `asof(close)` is the provisional count if the week ended at this close — what a
    chart shows mid-week. Neither looks past the current bar.
    """
    __slots__ = ("td", "weekly", "provisional")

    def __init__(self, side="buy"):
        self.td = TDSetup(side)
        self.weekly = 0          # count as of the last COMPLETED week
        self.provisional = 0     # count if this week closed at today's close

    def update(self, close, week_end):
        self.provisional = self.td.peek(close)
        if week_end:
            self.weekly = self.td.update(close)
        return self.weekly

class Ring:
    """Fixed-length history of recent values, newest last; ring[-1] is the current bar."""
    __slots__ = ("buf",)

    def __init__(self, n):
        self.buf = deque(maxlen=n)

    def push(self, x):
        self.buf.append(x)

    def __getitem__(self, k):
        return self.buf[k]

    def __len__(self):
        return len(self.buf)

    def full(self):
        return len(self.buf) == self.buf.maxlen

class SMA:
    __slots__ = ("n", "buf", "total")

    def __init__(self, n):
        self.n, self.buf, self.total = n, deque(), 0.0

    def update(self, x):
        self.buf.append(x); self.total += x
        if len(self.buf) > self.n:
            self.total -= self.buf.popleft()
        return self.total / self.n if len(self.buf) == self.n else None
