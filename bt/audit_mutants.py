"""Deliberately planted bugs for the audit: each must make `python -m bt test` fail.

Every entry is (name, file, exact text, replacement). An entry whose text is no longer
found is reported as stale, so the list cannot silently stop testing anything.
"""
MUTANTS = [
    ("same-bar entry (buy at the signal close)", "bt/study.py", "entry = b.o[e]", "entry = b.c[i]"),
    ("dividend counted on the entry bar", "bt/study.py", "divs = cum[x] - cum[e]", "divs = cum[x] - cum[i]"),
    ("costs dropped from study", "bt/study.py", "net = (b.c[x] * (1 - cost)", "net = (b.c[x] * (1 - 0)"),
    ("off-by-one holding period", "bt/study.py", "x = i + h\n", "x = i + h + 1\n"),
    ("TD count without the price flip", "bt/signals.py", "return 1 if flip else 0", "return 1"),
    ("TD compares to 3 bars back", "bt/signals.py", "if (close < h[1]) if self.buy else (close > h[1]):", "if (close < h[2]) if self.buy else (close > h[2]):"),
    ("ledger forgets exit costs in cash", "bt/ledger.py", "self.cash += q * f.price - f.costs", "self.cash += q * f.price"),
    ("ledger drops dividends from trades", "bt/ledger.py", "lot.divs += amt", "pass"),
    ("sim fills stops at the stop even on a gap", "bt/sim.py", 'self._fill(o, day, b.o[i], "stop", i, b)', 'self._fill(o, day, o.price if o.price <= b.h[i] and o.price >= b.l[i] else b.o[i], "stop", i, b)'),
    ("sim exits one bar late", "bt/sim.py", "if p.bars_held >= self.hold - 1:", "if p.bars_held >= self.hold:"),
    ("weekly count commits mid-week", "bt/signals.py", "        if week_end:\n            self.weekly = self.td.update(close)", "        if True:\n            self.weekly = self.td.update(close)"),
    ("universe membership ignored", "bt/study.py", "if not mask[i] or d < self.start", "if d < self.start"),
    ("instrument type not checked", "bt/bars.py", "if allowed_types is not None and itype not in allowed_types:", "if False:"),
    ("reused-ticker check skipped", "bt/universe.py", "if first_bar <= eff + self.MISMATCH_DAYS:", "if True:"),
    ("bad-tick spikes tolerated", "bt/bars.py", "if spikes >= MAX_SPIKES:", "if spikes >= 99:"),
    ("liquid ranking applied same month", "bt/universe.py", "ranks.setdefault(cls.month_key(b.d[i]) + 1, [])", "ranks.setdefault(cls.month_key(b.d[i]), [])"),
    ("short pays no dividends", "bt/study.py", "- b.c[x] * (1 + cost) - divs) / entry", "- b.c[x] * (1 + cost)) / entry"),
    ("short compared with random longs", "bt/study.py", "self.base_by_dir[self.direction[s.name]][h]", "self.base_by_dir['long'][h]"),
    ("RSI average gain frozen after the seed", "bt/signals.py", "self.avg_g = (self.avg_g * (self.n - 1) + g) / self.n", "self.avg_g = (self.avg_g * (self.n - 1) + g) / self.n if False else self.avg_g"),
    ("RSI warm-up one change short", "bt/signals.py", "if self.k == self.n:", "if self.k == self.n - 1:"),
    ("ensemble window off by one", "bt/ensemble.py", "recent = st[\"since\"][j] is not None and st[\"since\"][j] < self.within", "recent = st[\"since\"][j] is not None and st[\"since\"][j] <= self.within"),
    ("ensemble anchor ignored", "bt/ensemble.py", "now_anchor = st[\"since\"][j] == 0", "now_anchor = True"),
    ("ensemble fires every bar while true", "bt/ensemble.py", "fired = on and not st[\"was\"]", "fired = on"),
    ("divergence swing low used before it is confirmed", "bt/ensemble.py", "if lp < min(before) and lp <= min(after) and self._at(self.rsis, p) is not None:", "if lp < min(before) and self._at(self.rsis, p) is not None:"),
    ("divergence RSI comparison reversed", "bt/ensemble.py", "div = low < pl and r_now > pr", "div = low < pl and r_now < pr"),
    ("weekly divergence evaluated mid-week", "bt/ensemble.py", "return False                   # weekly divergence exists only on a finished week", "pass"),
    ("negation does nothing", "bt/ensemble.py", "        return not self.inner.update(st, bar)", "        return self.inner.update(st, bar)"),
]
