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

class RSI:
    """J. Welles Wilder's Relative Strength Index (New Concepts in Technical Trading
    Systems, 1978), streaming.

    change   close[t] - close[t-1]; gain = max(change, 0), loss = max(-change, 0)
             (an unchanged close is a zero gain AND a zero loss, and still counts)
    seed     after the first n changes: avg_gain = mean(gains), avg_loss = mean(losses)
    smooth   thereafter: avg = (avg * (n - 1) + current) / n     (Wilder's smoothing,
             an exponential average with alpha = 1/n — NOT a simple moving average)
    value    100 - 100 / (1 + avg_gain / avg_loss); 100 when avg_loss is 0 and avg_gain > 0;
             50 when both are 0 (a perfectly flat series has no direction)
    `value` is None until n changes (n + 1 closes) have been seen.
    """
    __slots__ = ("n", "prev", "k", "sum_g", "sum_l", "avg_g", "avg_l", "value")

    def __init__(self, n=14):
        if n < 1:
            raise ValueError("RSI period must be >= 1")
        self.n = n
        self.prev = None
        self.k = 0                     # changes seen
        self.sum_g = self.sum_l = 0.0
        self.avg_g = self.avg_l = None
        self.value = None

    def update(self, close):
        if self.prev is not None:
            ch = close - self.prev
            g, l = (ch, 0.0) if ch > 0 else (0.0, -ch)
            self.k += 1
            if self.k <= self.n:
                self.sum_g += g; self.sum_l += l
                if self.k == self.n:
                    self.avg_g, self.avg_l = self.sum_g / self.n, self.sum_l / self.n
            else:
                self.avg_g = (self.avg_g * (self.n - 1) + g) / self.n
                self.avg_l = (self.avg_l * (self.n - 1) + l) / self.n
            if self.avg_g is not None:
                if self.avg_l == 0:
                    self.value = 100.0 if self.avg_g > 0 else 50.0
                else:
                    self.value = 100.0 - 100.0 / (1.0 + self.avg_g / self.avg_l)
        self.prev = close
        return self.value
