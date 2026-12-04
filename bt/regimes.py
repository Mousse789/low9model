"""Market regimes, computed causally from S&P 500 index closes (^GSPC).

Each definition maps a trading day to True (bear) or False (bull), using only closes up
to and including that day. Days before a definition has enough history are absent.
"""
from collections import deque

from .signals import SMA

def below_sma(days, closes, n):
    sma, out = SMA(n), {}
    for d, c in zip(days, closes):
        m = sma.update(c)
        if m is not None:
            out[d] = c < m
    return out

def drawdown(days, closes, lookback=252, pct=0.10):
    """Bear when the close is `pct` or more below the highest close of the previous
    `lookback` trading days (today excluded from the window)."""
    prev, out = deque(maxlen=lookback), {}
    for d, c in zip(days, closes):
        if len(prev) == lookback:
            out[d] = c <= (1 - pct) * max(prev)
        prev.append(c)
    return out

DEFINITIONS = {
    "sma200": ("S&P 500 below its 200-day average", lambda d, c: below_sma(d, c, 200)),
    "sma100": ("S&P 500 below its 100-day average", lambda d, c: below_sma(d, c, 100)),
    "sma250": ("S&P 500 below its 250-day average", lambda d, c: below_sma(d, c, 250)),
    "dd10": ("S&P 500 at least 10% below its prior 252-day closing high", lambda d, c: drawdown(d, c)),
}

def load(loader, names):
    """{name: {day: is_bear}} for the requested definitions."""
    g = loader.load("^GSPC", check_calendar=False)
    return {n: DEFINITIONS[n][1](list(g.d), list(g.c)) for n in names}
