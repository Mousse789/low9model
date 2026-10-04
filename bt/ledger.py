"""The ledger: fills are the only source of truth.

Cash, positions, open lots, closed trades and equity are all consequences of the fill
list (plus dividends). Profit is therefore available two independent ways:

    from cash:    equity - initial = cash + market value of positions - initial
    from trades:  realized P&L of closed trades + unrealized P&L of open lots

`check()` asserts the two agree to a fraction of a cent, along with the other invariants,
after every bar. A bookkeeping bug cannot hide: it breaks the equality on the bar it
happens.
"""
from dataclasses import dataclass, field

TOL = 1e-6          # relative tolerance for float reconciliation

class LedgerError(AssertionError):
    pass

@dataclass
class Fill:
    day: int
    sym: str
    qty: float              # + bought, - sold
    price: float            # within that day's [low, high]
    costs: float            # commission + slippage, currency
    decided: int            # day the order was decided (must be < day)
    kind: str               # moo / moc / stop / limit / delist
    reason: str = ""

@dataclass
class Lot:
    sym: str
    qty: float
    price: float
    costs: float            # entry costs still attached to the remaining qty
    day: int
    divs: float = 0.0       # dividends received while open
    meta: dict = field(default_factory=dict)

@dataclass
class Trade:
    sym: str
    entry_day: int
    exit_day: int
    qty: float
    entry_price: float
    exit_price: float
    costs: float
    divs: float
    pnl: float
    ret: float              # pnl / cash paid at entry = cash received / cash paid - 1
    exit_kind: str
    meta: dict

class Ledger:
    def __init__(self, initial_cash, allow_margin=False):
        self.initial = float(initial_cash)
        self.cash = float(initial_cash)
        self.allow_margin = allow_margin
        self.lots = {}               # sym -> [Lot] FIFO
        self.fills, self.trades = [], []
        self.realized = 0.0
        self.dividends = 0.0
        self.costs = 0.0
        self.net_filled = {}         # sym -> sum of fill quantities (kept apart from the lots)

    # ---------- state ----------
    def qty(self, sym):
        return sum(l.qty for l in self.lots.get(sym, ()))

    def positions(self):
        return {s: self.qty(s) for s, ls in self.lots.items() if ls}

    def equity(self, prices):
        return self.cash + sum(l.qty * prices[s] for s, ls in self.lots.items() for l in ls)

    # ---------- events ----------
    def apply(self, f: Fill, meta=None):
        if f.day <= f.decided:
            raise LedgerError(f"{f.sym}: fill on {f.day} for an order decided on {f.decided} — same-bar fill")
        if f.qty == 0:
            return
        self.fills.append(f)
        self.costs += f.costs
        self.net_filled[f.sym] = self.net_filled.get(f.sym, 0.0) + f.qty
        if f.qty > 0:
            self.cash -= f.qty * f.price + f.costs
            self.lots.setdefault(f.sym, []).append(Lot(f.sym, f.qty, f.price, f.costs, f.day, meta=dict(meta or {})))
        else:
            q = -f.qty
            if q > self.qty(f.sym) * (1 + TOL) + 1e-9:
                raise LedgerError(f"{f.sym}: selling {q} but holding {self.qty(f.sym)} (shorting not supported)")
            self.cash += q * f.price - f.costs
            lots = self.lots[f.sym]
            remaining = q
            while remaining > 1e-12:
                lot = lots[0]
                take = min(lot.qty, remaining)
                frac = take / lot.qty
                exit_costs = f.costs * (take / q)
                entry_costs, divs = lot.costs * frac, lot.divs * frac
                pnl = take * (f.price - lot.price) - entry_costs - exit_costs + divs
                self.trades.append(Trade(f.sym, lot.day, f.day, take, lot.price, f.price,
                                         entry_costs + exit_costs, divs, pnl,
                                         pnl / (take * lot.price + entry_costs), f.kind, lot.meta))
                self.realized += pnl
                lot.qty -= take; lot.costs -= entry_costs; lot.divs -= divs
                remaining -= take
                if lot.qty <= 1e-12:
                    lots.pop(0)
            if not lots:
                del self.lots[f.sym]

    def dividend(self, sym, per_share):
        """Cash dividend on its ex-date, to the lots held at the prior close."""
        for lot in self.lots.get(sym, ()):
            amt = lot.qty * per_share
            lot.divs += amt
            self.cash += amt
            self.dividends += amt

    # ---------- invariants ----------
    def check(self, prices, day):
        eq = self.equity(prices)
        unreal = sum(l.qty * (prices[s] - l.price) - l.costs + l.divs for s, ls in self.lots.items() for l in ls)
        via_trades = self.realized + unreal
        via_cash = eq - self.initial
        if abs(via_trades - via_cash) > TOL * max(1.0, abs(self.initial)):
            raise LedgerError(f"day {day}: P&L from trades {via_trades:.6f} != from cash {via_cash:.6f}")
        if not self.allow_margin and self.cash < -TOL * max(1.0, self.initial):
            raise LedgerError(f"day {day}: cash went negative ({self.cash:.2f}) without margin")
        for s, net in self.net_filled.items():
            if abs(net - self.qty(s)) > 1e-6 * max(1.0, abs(net)):
                raise LedgerError(f"day {day}: {s} position {self.qty(s)} != sum of its fills {net}")
        return eq
