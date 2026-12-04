# bt — a backtest framework you can verify

Standard library only. Built so a wrong number has nowhere to hide: every class of bug
that has burned past backtests is either impossible by design or caught by a check that
runs every time.

```bash
python -m bt fetch                         # download/resume today's price snapshot (~6k symbols, 1989→now)
python -m bt check                         # validate every series; write check.json
python -m bt test                          # verification suite (75 tests, ~5 s)
python -m bt audit --mutations            # full accuracy audit -> bt/audits/<date>.md (~12 min)
python -m bt study low9 --universe both    # signal study: low-9 vs random entry, 1990→now
python -m bt sim low9 --signal daily --slots 10 --hold 10   # portfolio through the ledger
```

Results are written to `data/bt/results/` with the snapshot fingerprint, the git commit
and a hash of the `bt` source, so any number can be traced to the data and code that
produced it.

## What it guarantees, and how

| Risk | How it is handled |
|---|---|
| **Using future data** | Strategies are fed one bar at a time (`on_bar(state, bar)`); they never receive an array. Orders decided after a close fill on the next bar or later — the ledger rejects same-bar fills. Strategies that opt into a vectorised `prepare(bars)` hook must pass the look-ahead canary before a study runs. |
| **Accounting errors** | Fills are the only source of truth. P&L is computed two independent ways (cash vs. trades) and must agree to a fraction of a cent on every bar; cash can't go negative; positions must equal the sum of fills; fill prices must lie within that day's low–high. |
| **Survivorship bias** | Universes are point-in-time: S&P 500 membership by date (1996→, earlier years flagged as backfilled), or top-N by trailing dollar volume re-ranked monthly from data available then. Coverage of members with data is reported per year. |
| **Bad / stale data** | Raw responses are stored byte-for-byte and hash-checked on every read. Load-time validation drops null/duplicate/non-positive bars, repairs OHLC, drops a still-forming bar, cross-checks dividends against adjusted closes, and excludes series with unadjusted splits or repeated one-day spike-and-revert prices (bad ticks). |
| **Reused tickers** | Index lists name tickers, not companies. A stock universe only accepts Yahoo instrument type `EQUITY` (old members like `FB`, `GLD`, `VO`, `GR` now point to ETFs and funds), and S&P membership is ignored where the price series starts after the member joined — a later company that took the ticker. |
| **Misleading win rates** | Every win rate is shown next to the base rate (random entry, same universe, same days, same trade rule) and the same-day base rate, with bootstrap intervals that resample whole dates so clustered signals aren't counted as independent. Results split by period, regime and year. |
| **Hidden assumptions** | Entry at next open, exit at a close fixed in advance, costs per side, dividends paid as cash on ex-dates, stop-before-limit on the same bar — all explicit settings, recorded in every result. |

## Verification suite (`tests/test_bt_*.py`)

- **Hand-computed answers** — TD counts on worked series (including the price-flip rule on
  equal closes); study outcomes with dividends and costs; ledger P&L and FIFO lots; every
  fill rule (gap-through stops, intraday stops/limits, stop-and-limit on one bar, cash limits).
- **Known answers** — buy-and-hold equals its hand calculation exactly.
- **Two implementations, one answer** — an independent array-based re-implementation of the
  study must match the framework exactly, on random walks and on real snapshot symbols; and
  the portfolio simulator with unlimited slots must reproduce the study's trade returns.
- **The checks bite** — tampering with the ledger by one cent fails reconciliation; a
  strategy that peeks one bar ahead is caught by the canary.
- **Mutation check** — the suite is run against 27 deliberately planted bugs (`bt/audit_mutants.py`) (same-bar
  entry, dividend on the wrong bar, dropped costs, off-by-one holds, wrong TD comparison,
  missing flip, ledger cost/dividend slips, gap-stop fill price, late exits, mid-week weekly
  commits, ignored membership, unchecked instrument type, skipped reused-ticker check,
  tolerated bad ticks, liquidity ranking used in its own month, short trades skipping dividends, short signals compared with random longs, RSI smoothing and warm-up errors, ensemble window/anchor/repeat-firing errors, divergence pivots used before they are confirmed or compared the wrong way, mid-week weekly divergence, negation ignored); every one makes it fail.

## Accuracy audit

`python -m bt audit` re-checks everything end to end and writes a dated report to
`bt/audits/`: raw-file hashes; the trading calendar against known closures; documented
S&P 500 closes; the Federal Reserve's official S&P 500 series; known splits; daily
returns, opens and dividends against Nasdaq as an independent source (with automatic
adjudication when the two disagree); S&P membership spot checks; the test suite and the
planted bugs; an independent re-implementation of the full S&P 500 study and of the
liquidity ranking; benchmark returns; determinism; look-ahead on real data; the live
scanner against the backtest; the simulator against the study on real stocks; interval
calibration; the website against the result files; and result provenance.

## What it cannot fix

- **Delisted stocks.** Yahoo doesn't serve them, so the S&P 500 universe is missing some
  members (coverage is reported per year) and the liquid universe is survivors only. The
  `snapshot` module is source-agnostic; a paid survivorship-free feed (Norgate, EODHD,
  Sharadar) can replace it without touching the rest.
- **Ticker reuse between two stocks whose histories both predate the membership** (e.g. a
  successor company that inherited the symbol) can't be detected from free data.
- **1990–1995 S&P membership** isn't public; those years use the January 1996 list and
  are reported separately as backfilled.
- **The future.** A verified backtest is an honest description of the past.

## Indicators and ensembles

`bt/signals.py` holds streaming indicators: TD Setup (daily/weekly, with the price-flip
rule), Wilder RSI (seeded with simple averages, then 1/n smoothing — verified against hand
values, an independent array version and pandas), and SMA.

`bt/ensemble.py` combines yes/no **components** into one strategy: `rule` ("all", "any"
or k-of-n), `within` (components may confirm each other within a few bars), `anchor`
(one component must be true on the signal bar), firing once when the combination turns
true. Components: `td_setup`, `td_setup_at_least`, `weekly_td_setup`, `weekly_td_at_least`,
`rsi_below`, `rsi_above`, `rsi_bull_divergence`, `close_above_sma`, `close_below_sma`; any
component can be negated with `"not": true`. Define an ensemble as JSON in
`bt/strategies/specs/` (see `example_low9_rsi.json`) and run `python -m bt study <spec-name>`; add an indicator by
writing one `Component` subclass and registering it in `COMPONENTS`.

Combining correlated indicators (TD setups and RSI both measure recent declines) can
look better in-sample by chance alone, so new combinations should be pre-registered
(`bt/preregistered/`) and confirmed on data they weren't chosen on.

## Adding a strategy

A signal is a small class with `name`, `description`, `new_state()` and
`on_bar(state, bar) -> bool` (True on the bar whose close completes the signal). Register
it in `bt/strategies/__init__.py` and run `python -m bt study <name>`. Use the streaming
indicators in `bt/signals.py` (or write your own that keep their own history).
