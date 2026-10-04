"""bt — a small, verifiable backtest framework.

Design rules (each one removes a class of bug):
  * Data is an immutable, fingerprinted snapshot; every result records which one it used.
  * Strategies are fed one bar at a time, so they cannot read the future.
  * Orders decided after day t's close fill on day t+1 or later — never on day t.
  * One ledger: fills are the only source of truth; cash, positions, equity and trade
    P&L are all derived from them and must reconcile on every bar.
  * Every assumption (fill price, costs, universe, period) is an explicit setting that
    is written into the result.

Modules:
  snapshot   fetch + store raw prices, manifest, load validated bars
  bars       Bars container, validation/repair, trading calendar
  universe   point-in-time universes (S&P 500 history, top-N liquid)
  signals    streaming indicators (TD Setup, ...)
  study      signal study: forward returns of every signal vs base rates
  stats      clustered bootstrap confidence intervals, breakdowns
  ledger     fills -> lots -> trades, with reconciliation invariants
  sim        portfolio simulation: orders, fills, ledger
  canary     look-ahead detection
"""
