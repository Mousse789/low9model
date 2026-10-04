"""Portfolio simulation: a strategy trading real cash through the ledger, day by day.

Each trading day, in this order:
  1. dividends     credited to lots held at the previous close (ex-date = today)
  2. fills         yesterday's orders, at today's prices:
                     open   moo orders, and stops/limits the open gapped through
                     day    stops/limits touched intraday (a stop and a limit on the same
                            bar: the stop is assumed to fill first — the conservative case)
                     close  moc orders
                   every fill price is checked against today's [low, high]
  3. delistings    a held series that has ended is closed at its last close
  4. bars          each symbol's bar is streamed to the strategy (warm-up included)
  5. close         positions marked to market; ledger invariants checked
  6. decide        strategy returns orders, which can only fill tomorrow or later
"""
import random
from datetime import date

from .bars import iso
from .ledger import Fill, Ledger, LedgerError
from .study import Bar, ENDED_IF_STALE

class Order:
    __slots__ = ("sym", "qty", "kind", "price", "decided", "reason", "meta")

    def __init__(self, sym, qty, kind="moo", price=None, decided=None, reason="", meta=None):
        if kind not in ("moo", "moc", "stop", "limit"):
            raise ValueError(kind)
        if kind in ("stop", "limit") and price is None:
            raise ValueError(f"{kind} order needs a price")
        self.sym, self.qty, self.kind, self.price = sym, qty, kind, price
        self.decided, self.reason, self.meta = decided, reason, meta or {}

class Position:
    __slots__ = ("qty", "entry_day", "entry_price", "bars_held", "meta")

class Book:
    """What a strategy may look at when deciding, after today's close."""

    def __init__(self, sim):
        self._sim = sim

    @property
    def positions(self):
        return self._sim.pos

    @property
    def cash(self):
        return self._sim.ledger.cash

    @property
    def equity(self):
        return self._sim.today_equity

class Sim:
    def __init__(self, loader, universe, strategy, start="1990-01-01", end=None, initial=100_000.0,
                 cost_bps=5.0, fractional=False, symbols=None, check_every_bar=True):
        if getattr(getattr(strategy, "signal", strategy), "direction", "long") != "long":
            raise ValueError("portfolio simulation is long-only; study short signals with `bt study`")
        self.loader, self.universe, self.strategy = loader, universe, strategy
        self.cal = loader.cal
        self.start = date.fromisoformat(start).toordinal()
        self.end = date.fromisoformat(end).toordinal() if end else self.cal.days[-1]
        self.cost = cost_bps / 1e4
        self.fractional = fractional
        self.ledger = Ledger(initial)
        self.symbols = symbols
        self.check_every_bar = check_every_bar
        self.counts = {"orders": 0, "filled": 0, "expired_no_bar": 0, "reduced_for_cash": 0,
                       "cancelled_no_cash": 0, "cancelled_no_position": 0, "delisted_closes": 0}

    def _shares(self, q):
        return q if self.fractional else float(int(q))

    def _fill(self, o, day, price, kind, i_bar, b):
        if not (b.l[i_bar] - 1e-9 <= price <= b.h[i_bar] + 1e-9):
            raise LedgerError(f"{o.sym} {iso(day)}: fill {price} outside bar range [{b.l[i_bar]}, {b.h[i_bar]}]")
        led = self.ledger
        if o.qty > 0:
            qty = o.qty
            need = qty * price * (1 + self.cost)
            if need > led.cash + 1e-9:
                qty = self._shares(led.cash / (price * (1 + self.cost)))
                if qty <= 0:
                    self.counts["cancelled_no_cash"] += 1; return
                self.counts["reduced_for_cash"] += 1
        else:
            held = led.qty(o.sym)
            if held <= 0:
                self.counts["cancelled_no_position"] += 1; return
            qty = -min(-o.qty, held)
        led.apply(Fill(day, o.sym, qty, price, abs(qty) * price * self.cost, o.decided, kind, o.reason), o.meta)
        self.counts["filled"] += 1
        if qty > 0:
            if o.sym in self.pos:
                p = self.pos[o.sym]; p.qty += qty
            else:
                p = Position(); p.qty, p.entry_day, p.entry_price, p.bars_held, p.meta = qty, day, price, 0, dict(o.meta)
                self.pos[o.sym] = p
        else:
            p = self.pos[o.sym]; p.qty += qty
            if p.qty <= 1e-12:
                del self.pos[o.sym]

    def _process_orders(self, day, today):
        def bar_of(o):
            i = today.get(o.sym)
            if i is None:
                self.counts["expired_no_bar"] += 1
            return i
        pending, self.pending = self.pending, []
        live = [(o, bar_of(o)) for o in pending]
        live = [(o, i) for o, i in live if i is not None]
        # open: moo sells, gap-through stops/limits, moo buys
        intraday = []
        for o, i in sorted(live, key=lambda t: t[0].qty > 0):
            b = self.bars[o.sym]
            if o.kind == "moo":
                self._fill(o, day, b.o[i], "moo", i, b)
            elif o.kind == "stop" and o.qty < 0 and b.o[i] <= o.price:
                self._fill(o, day, b.o[i], "stop", i, b)
            elif o.kind == "limit" and o.qty < 0 and b.o[i] >= o.price:
                self._fill(o, day, b.o[i], "limit", i, b)
            elif o.kind in ("stop", "limit"):
                intraday.append((o, i))
        # intraday: stops before limits
        for o, i in sorted(intraday, key=lambda t: t[0].kind != "stop"):
            b = self.bars[o.sym]
            if o.kind == "stop" and o.qty < 0 and b.l[i] <= o.price:
                self._fill(o, day, o.price, "stop", i, b)
            elif o.kind == "limit" and o.qty < 0 and b.h[i] >= o.price:
                self._fill(o, day, o.price, "limit", i, b)
        # close
        for o, i in live:
            if o.kind == "moc":
                self._fill(o, day, self.bars[o.sym].c[i], "moc", i, self.bars[o.sym])

    def run(self, progress=False):
        pool = self.symbols or self.universe.pool
        self.bars, masks, ptr, states = {}, {}, {}, {}
        for sym in pool:
            b = self.loader.load(sym)
            if b is None or not b.ok:
                continue
            self.bars[sym], masks[sym], ptr[sym] = b, self.universe.mask(sym, b.d), 0
            states[sym] = self.strategy.prepare(b) if hasattr(self.strategy, 'prepare') else self.strategy.new_state()
        stale_day = self.cal.stale_cutoff(ENDED_IF_STALE)
        self.pos, self.pending, self.equity_curve = {}, [], []
        self.today_equity = self.ledger.initial
        last_close = {}
        book = Book(self)
        bar = Bar()
        first = min((b.d[0] for b in self.bars.values()), default=self.end)
        days = [d for d in self.cal.days if first <= d <= self.end]
        for k, day in enumerate(days):
            trading = day >= self.start
            today = {}
            for sym, b in self.bars.items():
                i = ptr[sym]
                if i < len(b) and b.d[i] == day:
                    today[sym] = i
                    ptr[sym] = i + 1
            # 1. dividends (to holders at the previous close)
            for sym in list(self.pos):
                i = today.get(sym)
                if i is not None and i in self.bars[sym].div:
                    self.ledger.dividend(sym, self.bars[sym].div[i])
            # 2. fills
            if trading and self.pending:
                self._process_orders(day, today)
            # 3. delistings
            for sym in list(self.pos):
                b = self.bars[sym]
                if b.d[-1] < day and b.d[-1] < stale_day:
                    o = Order(sym, -self.pos[sym].qty, "moc", decided=day - 1, reason="series ended")
                    self.ledger.apply(Fill(day, sym, o.qty, b.c[-1], abs(o.qty) * b.c[-1] * self.cost,
                                           o.decided, "delist", o.reason), None)
                    del self.pos[sym]
                    self.counts["delisted_closes"] += 1
            # 4. stream bars
            fired = []
            for sym, i in today.items():
                b = self.bars[sym]
                bar.sym, bar.day, bar.open, bar.high, bar.low, bar.close, bar.volume = sym, day, b.o[i], b.h[i], b.l[i], b.c[i], b.v[i]
                bar.week_end = self.cal.is_week_end(day)
                last_close[sym] = b.c[i]
                if self.strategy.on_bar(states[sym], bar) and trading and masks[sym][i]:
                    fired.append((sym, states[sym], b.c[i]))
                if sym in self.pos:
                    self.pos[sym].bars_held += 1
            # 5. mark to market + invariants
            if self.check_every_bar or k == len(days) - 1:
                self.today_equity = self.ledger.check(last_close, day)
                held = self.ledger.positions()
                if set(held) != set(self.pos) or any(abs(held[s] - self.pos[s].qty) > 1e-9 for s in held):
                    raise LedgerError(f"{iso(day)}: strategy-facing positions disagree with the ledger")
            else:
                self.today_equity = self.ledger.equity(last_close)
            if trading:
                self.equity_curve.append((day, self.today_equity))
                # 6. decide
                orders = self.strategy.orders(day, fired, book, last_close) or []
                for o in orders:
                    o.decided = day
                    if o.qty > 0:
                        o.qty = self._shares(o.qty)
                        if o.qty <= 0:
                            continue
                    self.pending.append(o)
                self.counts["orders"] += len(orders)
            if progress and k % 1000 == 0:
                print(f"    {iso(day)}  equity {self.today_equity:,.0f}  positions {len(self.pos)}", flush=True)
        return self

    def results(self):
        tr = self.ledger.trades
        eq = [e for _, e in self.equity_curve]
        peak, mdd = 0.0, 0.0
        for e in eq:
            peak = max(peak, e); mdd = min(mdd, e / peak - 1 if peak else 0.0)
        years = (self.equity_curve[-1][0] - self.equity_curve[0][0]) / 365.25 if len(eq) > 1 else 0
        wins = [t for t in tr if t.pnl > 0]
        return {
            "trades": len(tr), "win_rate": len(wins) / len(tr) if tr else None,
            "avg_trade_ret": sum(t.ret for t in tr) / len(tr) if tr else None,
            "final_equity": eq[-1] if eq else None,
            "cagr": (eq[-1] / eq[0]) ** (1 / years) - 1 if years > 0 else None,
            "max_drawdown": mdd, "costs": self.ledger.costs, "dividends": self.ledger.dividends,
            "counts": self.counts,
        }

class Low9Portfolio:
    """Buy low-9 signals with equal-sized slots; exit after `hold` bars (at that close) or
    on a stop below the setup's lowest low. When more names signal than there are free
    slots, the pick is a seeded random draw — unbiased, and re-runnable with other seeds
    to see how much the result depends on luck of selection."""

    def __init__(self, signal, slots=10, hold=10, stop=None, seed=0):
        if hold < 2:
            raise ValueError("hold must be >= 2 (exit is a market-on-close order decided the day before)")
        self.signal, self.slots, self.hold, self.stop, self.seed = signal, slots, hold, stop, seed
        self.name = f"{signal.name}_portfolio_s{slots}_h{hold}" + (f"_{stop}" if stop else "")

    def new_state(self):
        from .signals import Ring
        return [self.signal.new_state(), Ring(9)]

    def on_bar(self, st, bar):
        st[1].push(bar.low)
        return self.signal.on_bar(st[0], bar)

    def orders(self, day, fired, book, closes):
        out = []
        for sym, p in book.positions.items():
            if self.stop == "setup_low" and "stop" in p.meta:
                out.append(Order(sym, -p.qty, "stop", price=p.meta["stop"], reason="below setup low"))
            if p.bars_held >= self.hold - 1:
                out.append(Order(sym, -p.qty, "moc", reason=f"time exit after {self.hold} bars"))
        free = self.slots - len(book.positions)
        cands = sorted((s for s in fired if s[0] not in book.positions), key=lambda s: s[0])
        random.Random(f"{self.seed}:{day}").shuffle(cands)
        for sym, st, close in cands[:max(free, 0)]:
            qty = (book.equity / self.slots) / close
            out.append(Order(sym, qty, "moo", reason="low-9 entry", meta={"stop": min(st[1].buf)}))
        return out
