# Market Desk — personal financial tooling

A small static site that brings several market tools together. It has an **Overview**
page with one summary card per tool, plus one page per tool, all sharing a sidebar, a
light/dark theme and one set of components. Tools so far:

- **Low-9 / High-9** (Signals): a TD Sequential scanner (九转序列), daily and weekly.
- **Backtests** (Research): results from the `bt` framework, which tests every signal from
  1990 to now against random entry, with pre-registered hypothesis tests.
- **AI Trade** (Macro): is the AI trade healthy or in danger? CoreWeave credit stress (CDS and a
  stock-implied default probability, liquidity vs maturities from its 10-Q), Anthropic's revenue
  trend (from its IPO prospectus), and wider gauges: semis, capex, Nvidia, credit spreads.
  Refresh with `python desk.py run ai`; hand-entered filing numbers live in
  `tools/ai/sources.json`, each with its source link. SEC EDGAR requires a contact in
  requests: put `{"sec_user_agent": "name email"}` in `local.json` (git-ignored).

Standard library only: no web framework and no build tooling. Each page is a single
self-contained HTML file, so the `site/` folder works opened from disk, emailed, or
hosted on GitHub Pages.

> Research only — **not financial advice**.

## Usage

```bash
python desk.py list                     # tools and whether each has data yet
python desk.py run low9                 # refresh Low-9 data, then rebuild the site
python desk.py run low9 --limit 100     # extra args go to the tool (here: scanner.py)
python desk.py run all                  # refresh every tool, then rebuild
python desk.py build                    # rebuild site/ from existing data/ only
```

Then open `site/index.html`.

## Layout

```
desk.py                 CLI: run tools, build the site
kit/                    the shared site framework
  config.py             site name, timezone, paths
  registry.py           which tools appear, in sidebar order
  shell.py              page shell: sidebar nav, header, footer, theme
  ui.py                 components: tiles, panels, folds, badges, icons, timestamps
  build.py              renders Overview + one page per tool
  assets/base.css       design tokens (light + dark) and shared component styles
  assets/base.js        theme toggle, mobile menu, timestamps in the site timezone
tools/
  low9/                 one folder per tool (see below)
  backtests/            shows the newest bt results (reads data/bt/results/)
bt/                     backtest framework (see bt/README.md)
tests/                  bt verification suite: python -m bt test
data/                   each tool's latest output, data/<slug>.json   (git-ignored)
site/                   the built HTML                                (git-ignored)
```

### Design rules

The shell is monochrome. Colour is used only for data, through five **tones**, so every
tool reads the same way:

| tone   | meaning                   | used for                                  |
|--------|---------------------------|-------------------------------------------|
| `pos`  | bullish / up / good       | low-9 side, win rates ≥ 55%               |
| `neg`  | bearish / down / bad      | high-9 side, win rates < 45%              |
| `acc`  | look here first           | daily + weekly confluence                 |
| `warn` | caution                   | missing earnings, middling scores         |
| `mut`  | de-emphasised             | stale or low-confidence items             |

Every helper in `kit/ui.py` takes a tone (`ui.tiles([("Label", 12, "pos")])`), and all
colours are CSS variables in `kit/assets/base.css`, defined once for each theme.

## Adding a tool

1. Create `tools/<slug>/__init__.py` with this interface:

   ```python
   META = dict(slug="watchlist", name="Watchlist", group="Portfolio",
               icon="list", blurb="One line for the Overview card.")

   def refresh(out_path, argv):   # optional: fetch data, write JSON to out_path
       ...

   def load():                    # optional: return data from somewhere other than
       ...                        #   data/<slug>.json (Backtests reads bt results)

   def summary(data):             # Overview card + sidebar badge
       return dict(kpis=[("Holdings", 12, ""), ("Up today", 8, "pos")],
                   asof=data["asof"], note="", foot="", badge=None)

   def render(data):              # the tool's page
       return dict(subtitle="...", meta=[], body="<html>", css="", js="")
   ```

2. Add it to `TOOLS` in `kit/registry.py`.
3. Run `python desk.py run <slug>`.

The sidebar groups tools by `META["group"]`, so new groups such as Portfolio, Research
or Macro appear as soon as a tool uses them. Icons: `grid pulse chart wallet calendar
globe list scale` (add more to `ICONS` in `kit/ui.py`). Build page bodies from
`kit/ui.py` components; put tool-only styles in a CSS file scoped under a root class
(as `tools/low9/page.css` does with `.l9`).

---

## Tool: Low-9 / High-9

Scans the liquid US universe and the S&P 500 for **TD Sequential setups**, on daily and
weekly bars.

- **Low 9** (TD Buy Setup): 9 consecutive closes each *below* the close 4 bars earlier.
  The downtrend may be exhausted; a bounce is possible.
- **High 9** (TD Sell Setup): 9 consecutive closes each *above* the close 4 bars earlier.
  The uptrend may be exhausted; a drop is possible.
- **★ Double 9**: the same side is signalling on both daily and weekly. One timeframe has
  completed its 9 and the other is at 7 or better.

Every completed 9 over about 2 years is backtested, and so is every confluence episode.
Weekly low-9s also get a 0–100 confidence score from a logistic model (`model.json`).
Prices come from Yahoo Finance's public chart and quote endpoints.

`python desk.py run low9` runs this pipeline:

| step | script | output |
|------|--------|--------|
| scan     | `tools/low9/scanner.py`  | setup counts, features, backtest |
| P/E      | `tools/low9/fetch_pe.py` | trailing/forward P/E + market cap (best-effort) |
| score    | `tools/low9/score.py`    | confidence score on weekly low-9s → `data/low9.json` |

Scanner options (pass after `run low9`): `--universe {liquid,sp500}`, `--topn N`,
`--limit N`, `--sleep S`.

### Trustworthy win rates: `bt`

The scanner's own backtest above is a quick 2-year estimate on today's stocks, so it is
optimistic. For numbers you can rely on, use the `bt` framework: 1990→now, point-in-time
universes, compared against random entry, and verified by its own test suite.

```bash
python -m bt fetch && python -m bt check && python -m bt test
python -m bt study low9 --universe both
python -m bt sim low9 --signal daily --slots 10 --hold 10
```

### Retraining the confidence model

Run from `tools/low9/`. This needs `numpy` and `scikit-learn`, used only here:

```bash
cd tools/low9
python occ.py            # every historical 9 with its features -> occ.json
python pe_list.py        # market caps for those tickers        -> pe.json
python score_model.py    # fit + time-split validation          -> model.json
```

### Other files

- `fetch_series.py` adds 6-month sparkline series (`spark`, `chg`). The new page doesn't
  use it.
- `app_builder_legacy.py` is the earlier standalone interactive dashboard (search,
  sort, sparklines). It still works on its own (`python app_builder_legacy.py in.json
  out.html`) but isn't part of the site.

## License

MIT (or your preference — edit this section).
