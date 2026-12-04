# Result: 2026-10-04-rsi-divergence

Run 2026-10-05T00:33:43+00:00 on snapshot 2026-10-03 (fingerprint f1d6f4a48ecaf911), code b4801bd (bt source 1f9869b8da924212). Registration: [2026-10-04-rsi-divergence.md](2026-10-04-rsi-divergence.md). Full numbers: `data/bt/results/20261004-173343-prereg-rsi-divergence.json`. Commit IDs were updated after a history rewrite on 2026-12-03 that changed only the author email; the code is identical (same bt source hash).

## Verdicts (liquidity ranks 2,001-3,000, 20-day same-day edge, 97.5% intervals, percentage points)

| | Candidate | Edge with divergence (C1) | With minus without (C2) | Weekly low-9s with the divergence | Win rate with / without / random | Verdict |
|---|---|---|---|---|---|---|
| D1 | `wlow9_weekly_div` |  -5.4 [-10.2, -0.3] |  -4.6 [-10.1, 0.7] | 405 of 9,203 (4%) |  45.4% /  49.3% /  49.8% | **NOT SUPPORTED** |
| D2 | `wlow9_daily_div` |  -1.3 [-3.8, 1.0] |  -0.5 [-3.3, 2.1] | 2,763 of 9,203 (30%) |  49.2% /  49.1% /  49.8% | **NOT SUPPORTED** |
| base | `wlow9` |  -1.0 [-2.4, 0.4] | - | - |  49.1% vs  49.8% random (n=9,203) | baseline |

The ranks 2,001-3,000 band has members from 2006 (fewer than 2,000 stocks with data before then).

## Ranks 2,001-3,000 (verdict universe): same-day edge by horizon

| Strategy | 5d | 10d | 20d | 60d |
|---|---|---|---|---|
| `wlow9` |  -0.6 [-1.9, 0.6] |  -0.1 [-1.4, 1.1] |  -1.0 [-2.4, 0.4] |  -2.3 [-3.8, -0.7] |
| `wlow9_weekly_div` |  -6.5 [-11.6, -1.3] |  -6.7 [-11.6, -2.2] |  -5.4 [-10.2, -0.3] |  -2.5 [-8.3, 2.6] |
| `wlow9_no_weekly_div` |  -0.4 [-1.7, 0.9] |   0.2 [-1.2, 1.5] |  -0.8 [-2.2, 0.6] |  -2.3 [-3.9, -0.8] |
| `wlow9_daily_div` |   0.7 [-1.3, 2.8] |  -0.7 [-2.8, 1.3] |  -1.3 [-3.8, 1.0] |  -1.5 [-4.0, 0.8] |
| `wlow9_no_daily_div` |  -1.2 [-2.8, 0.4] |   0.1 [-1.5, 1.6] |  -0.8 [-2.3, 0.7] |  -2.7 [-4.4, -1.0] |
| D1 with minus without |  -6.1 [-11.1, -0.7] |  -6.9 [-11.9, -1.7] |  -4.6 [-10.1, 0.7] |  -0.2 [-6.2, 5.6] |
| D2 with minus without |   1.9 [-0.7, 4.6] |  -0.8 [-3.4, 1.5] |  -0.5 [-3.3, 2.1] |   1.2 [-1.7, 4.0] |

## S&P 500 (descriptive): same-day edge by horizon

| Strategy | 5d | 10d | 20d | 60d |
|---|---|---|---|---|
| `wlow9` |   0.4 [-1.2, 2.1] |   1.2 [-0.5, 2.7] |   1.8 [0.3, 3.3] |   1.0 [-0.6, 2.6] |
| `wlow9_weekly_div` |   3.3 [-3.9, 10.3] |   7.7 [1.6, 13.6] |   5.4 [-0.9, 12.0] |  -0.2 [-6.5, 5.6] |
| `wlow9_no_weekly_div` |   0.3 [-1.3, 2.0] |   0.9 [-0.7, 2.5] |   1.7 [0.2, 3.2] |   1.1 [-0.7, 2.8] |
| `wlow9_daily_div` |   0.5 [-2.1, 3.0] |   0.8 [-1.8, 3.3] |  -0.2 [-2.9, 2.4] |   0.6 [-2.1, 3.2] |
| `wlow9_no_daily_div` |   0.4 [-1.4, 2.5] |   1.3 [-0.6, 3.1] |   2.7 [0.9, 4.4] |   1.2 [-0.5, 3.0] |
| D1 with minus without |   2.9 [-4.0, 10.1] |   6.8 [0.0, 13.5] |   3.7 [-3.1, 10.3] |  -1.3 [-7.3, 4.5] |
| D2 with minus without |   0.1 [-3.2, 3.3] |  -0.5 [-3.6, 2.8] |  -2.8 [-5.8, 0.4] |  -0.6 [-3.9, 2.5] |

## Top 1,000 liquid (descriptive): same-day edge by horizon

| Strategy | 5d | 10d | 20d | 60d |
|---|---|---|---|---|
| `wlow9` |   0.4 [-0.6, 1.4] |   1.0 [0.0, 2.0] |   1.6 [0.7, 2.6] |  -0.1 [-1.1, 0.9] |
| `wlow9_weekly_div` |   0.2 [-4.3, 4.7] |   3.1 [-1.0, 6.9] |   0.1 [-4.2, 4.0] |  -0.3 [-4.3, 3.5] |
| `wlow9_no_weekly_div` |   0.4 [-0.6, 1.4] |   0.9 [-0.1, 1.9] |   1.6 [0.7, 2.6] |  -0.1 [-1.1, 0.9] |
| `wlow9_daily_div` |   0.9 [-0.7, 2.3] |   0.9 [-0.6, 2.5] |   0.7 [-0.7, 2.2] |  -0.2 [-1.8, 1.3] |
| `wlow9_no_daily_div` |   0.2 [-0.9, 1.4] |   1.0 [-0.1, 2.1] |   1.9 [0.9, 2.9] |  -0.0 [-1.1, 1.0] |
| D1 with minus without |  -0.2 [-5.1, 4.2] |   2.2 [-1.7, 5.9] |  -1.5 [-6.0, 2.6] |  -0.2 [-4.5, 3.8] |
| D2 with minus without |   0.6 [-1.3, 2.6] |  -0.1 [-1.9, 1.7] |  -1.2 [-3.0, 0.6] |  -0.2 [-2.0, 1.8] |

