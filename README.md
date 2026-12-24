# stockscanner

[![CI](https://github.com/vinayaroratech/stockscanner/actions/workflows/ci.yml/badge.svg)](https://github.com/vinayaroratech/stockscanner/actions/workflows/ci.yml)
[![Daily scan](https://github.com/vinayaroratech/stockscanner/actions/workflows/daily.yml/badge.svg)](https://github.com/vinayaroratech/stockscanner/actions/workflows/daily.yml)
[![Dashboard](https://img.shields.io/badge/dashboard-live-2f6fde.svg)](https://vinayaroratech.github.io/stockscanner/)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue.svg)

**An open-source technical stock scanner for NSE India equities, with honest backtests.**

**[Today's results on the dashboard →](https://vinayaroratech.github.io/stockscanner/)**

stockscanner runs 46 technical scans (breakouts, momentum, volume, trend, chart and
candlestick patterns) over daily price data, and measures what actually happened after
every past signal, so you can see which scans have an edge and which don't.

> ⚠️ **Not investment advice.** stockscanner is an educational tool. Read the
> [disclaimer](DISCLAIMER.md) before using its output.

## Why stockscanner

- **Every scan is backtested against a baseline.** Results show win rate, average and
  median forward return, and the *excess* return over simply buying any stock on any day,
  after trading costs.
- **Small and readable.** One short function per scan, with no TA-Lib or other native
  dependencies. Indicators are written in plain pandas and NumPy.
- **Tested.** Unit tests cover every scan and indicator, and a test proves that the
  backtest never looks at future data.
- **Configurable.** Every threshold lives in one YAML file, which is validated so that
  typos fail loudly.
- **Official data.** Prices come from NSE's own daily bhavcopy files, adjusted for splits
  and bonuses from NSE's corporate-action announcements and checked for bad bars.
  Yahoo Finance is available as an alternative.
- **Free to run.** No API keys and no paid data.

## Quick start

Requires Python 3.11 or newer.

```bash
pip install -e ".[dev]"        # from a clone (PyPI release coming soon)

stockscanner list                                  # all scans with descriptions
stockscanner scan                                  # every scan on the Nifty 50
stockscanner scan --scans breakout52w,volume_spike
stockscanner scan --scans volume_spike,rsi_macd --all   # must match ALL listed scans
stockscanner scan --symbols TCS,INFY --csv out.csv
stockscanner backtest --scans volume_spike --horizon 10
```

Run scans after the market closes (15:30 IST); before then, the latest daily bar is incomplete.

## Data

By default, prices come from NSE's daily **bhavcopy** files, the exchange's official
end-of-day prices, which also include delivery percentage. They are stored under
`cache/nse/` and updated automatically before each scan. The first run downloads the
whole period, at roughly one second per trading day (about 8 minutes for two years);
after that, each update fetches only the new days. Weekends and holidays are checked once
too, so special sessions such as Budget-day weekends and Muhurat trading are included.

```bash
stockscanner data update --period 5y    # backfill or update (safe to interrupt and re-run)
stockscanner data check --universe nifty500    # quality report
stockscanner data info
stockscanner scan --source yahoo        # use Yahoo Finance instead
```

NSE publishes raw prices, so a 1:5 split looks like an 80% crash. stockscanner reads
splits, bonuses and consolidations from NSE's corporate-action announcements and adjusts
earlier prices when the data is loaded. Dividends are not adjusted. Rights issues and
demergers can't be read reliably from the announcement text, so `data check` flags any
move over 40% that no adjustment explains.

Universes: `nifty50`, `niftynext50`, `nifty100`, `nifty200`, `nifty500`, `midcap50`,
`midcap100`, `midcap150`, `smallcap50`, `smallcap100`, `smallcap250` and `all`
(every listed EQ stock). The lists are downloaded from NSE and cached for a week.

## Daily pipeline

A GitHub Actions workflow ([`daily.yml`](.github/workflows/daily.yml)) runs every
evening after NSE publishes the day's data. It updates the data, runs every scan on the
Nifty 500 and publishes the results to the
[`data` branch](https://github.com/vinayaroratech/stockscanner/tree/data):

| File | Contents |
|---|---|
| `results/latest.json` | Every match with close, change %, volume vs its 20-day average, delivery % and the scan's details |
| `results/latest.csv` | The same matches as a flat table |
| `results/YYYY/YYYY-MM-DD.json` | One file per trading day, kept for a year |
| `quality/latest.json` | Data quality issues |

Each run also shows a summary table on its Actions page. The job is free on a public
repository. NSE's raw price files stay in the Actions cache and are not republished;
only the scan results are. To run it yourself:

```bash
stockscanner daily --universe nifty500 --out results-dir
```

In a fork, start the workflow by hand from the Actions tab. To run it on a schedule, set
the repository variable `RUN_DAILY=true`. Optional variables: `SCAN_UNIVERSE` (default
`nifty500`) and `SCAN_PERIOD` (default `2y`).

## Dashboard

The [dashboard](https://vinayaroratech.github.io/stockscanner/) shows the latest results:
every matching stock with its close, change, volume against its 20-day average, delivery %
and the scans it matched. Click a stock for each scan's details and a chart link, click
scans to see stocks that match all of them, and pick any session from the last year.
Filters are kept in the URL, so a filtered view can be shared as a link.

It is a static page ([`dashboard/`](dashboard/), no build step) that
[`pages.yml`](.github/workflows/pages.yml) deploys to GitHub Pages with the published
results after every daily run. In a fork, enable Pages (Settings → Pages → Source:
GitHub Actions) and set the variable `DEPLOY_PAGES=true`. To preview it locally, put the
dashboard files next to a `daily` output and serve the folder:

```bash
stockscanner daily --out site --no-update && cp dashboard/* site/
python -m http.server --directory site
```

## Telegram alerts

When a new session is published, the daily workflow can post a digest to a Telegram chat
or channel: the stocks matching the most scans, then each scan's matches, with a link to
the dashboard.

1. Create a bot: message [@BotFather](https://t.me/BotFather) and send `/newbot`.
2. Add the bot to your channel or group (as an admin for a channel), or message it
   directly. Then open `https://api.telegram.org/bot<token>/getUpdates` to find the chat id.
3. Add the repository secrets `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID`
   (Settings → Secrets and variables → Actions).
4. Optional: set the variable `ALERT_SCANS`, e.g. `breakout52w,volume_spike,golden_cross`,
   to include only those scans.

Without the secrets, the step is skipped. You can preview or send a digest yourself:

```bash
stockscanner alert --results site/results/latest.json --dry-run
TELEGRAM_BOT_TOKEN=... TELEGRAM_CHAT_ID=... stockscanner alert --results site/results/latest.json
```

## Configuration

```bash
stockscanner init-config      # writes stockscanner.yaml listing every default
```

```yaml
universe: nifty50
cost_bps: 20
scans: [breakout52w, volume_spike, vcp_minervini]
scan_params:
  volume_spike: {ratio: 3}
  rsi_range: {min_rsi: 60, max_rsi: 80}
```

Command-line flags override the file. Unknown scans or parameters are rejected with a clear message.

## Scans

| Group | Scans |
|---|---|
| Breakouts | `breakout52w`, `approaching52w`, `high10_break`, `breaking_out_now`, `atr_cross`, `consolidation`, `nr4_trend` |
| Breakdowns | `low52w_break`, `low10_break` |
| Momentum | `rsi_macd`, `rsi_range`, `rsi_rising`, `rsi_ma_cross`, `rsi_divergence`, `cci_range`, `high_momentum`, `macd_hist_neg` |
| Trend | `short_term_bullish` (Ichimoku), `higher_highs` (SuperTrend), `lower_highs`, `aroon_bullish`, `golden_cross`, `ma_cross`, `ma_reversal`, `trendline_support`, `atr_trailing_buy`, `psar_rsi_reversal` |
| Volume | `volume_spike`, `lowest_volume`, `vsa` (volume spread analysis) |
| Patterns | `vcp_minervini`, `ttm_squeeze_release`, `ttm_squeeze_on`, `nr7`, `inside_bar` |
| Candlesticks | `hammer`, `shooting_star`, `bullish_engulfing`, `bearish_engulfing`, `morning_star`, `evening_star` |
| Price action | `rising_3d`, `super_gainer`, `gap_up` |

Run `stockscanner list` for one-line descriptions. Many scans are adapted from the rules in
[PKScreener](https://github.com/pkjmesra/PKScreener) (MIT). Where a PKScreener threshold was
in raw price units (which treats a ₹50 stock and a ₹5,000 stock differently), it has been
rescaled. Code comments mark each place where a scan deliberately differs from PKScreener.

## How the backtest works

For every trading day after a one-year warm-up, each scan sees **only data up to that day**.
A signal at the close is entered at the **next day's open** and exited at the close 1, 5 or
10 days later, net of a round-trip cost (default 20 bps). Each scan is compared with a
**baseline**: entering every stock on every day over the same period.

Known limitations, also printed with every report:

- **Survivorship bias.** The universe is *today's* index members, which flatters
  every scan, and especially those that buy weakness.
- **Overlapping signals.** Signals on consecutive days are not independent, so signal
  counts overstate the evidence.
- **One market regime.** The default test uses five years of large-cap data.

## Project layout

```
stockscanner/
  data/         NSE bhavcopy store, corporate actions, calendar, quality checks, Yahoo, universes
  indicators.py RSI, MACD, ATR, Bollinger, Keltner, CCI, MFI, Aroon, PSAR, SuperTrend, Ichimoku...
  scans/        one module per scan group; @scan registers a function
  engine.py     runs scans over a universe
  daily.py      the daily job: update, scan, write JSON/CSV results
  alerts.py     Telegram digest of the daily results
  backtest.py   event-study backtest
  config.py     YAML configuration
  cli.py        command-line interface
dashboard/      static results dashboard (GitHub Pages)
tests/
```

## Adding a scan

```python
from .base import scan

@scan("my_scan", "One-line description")
def my_scan(df, threshold: float = 2.0):     # df: daily OHLCV, oldest first
    if df["Close"].iloc[-1] > threshold * df["Close"].iloc[-20]:
        return {"close": round(df["Close"].iloc[-1], 2)}   # values shown in results
    return None
```

The scan is picked up by `list`, `scan`, `backtest` and the config file automatically.
See [CONTRIBUTING.md](CONTRIBUTING.md) for what a scan pull request needs: tests and a backtest.

## Roadmap

- [x] 46 scans, backtest, config, CLI
- [x] NSE official daily data (bhavcopy), corporate-action adjustment, holiday calendar
- [x] Free daily pipeline on GitHub Actions
- [x] Public results dashboard (GitHub Pages) and Telegram alerts
- [ ] Liquidity, relative-strength and market-regime filters
- [ ] Walk-forward and portfolio-level backtests
- [ ] PyPI release

## License

[MIT](LICENSE). Not affiliated with NSE, Yahoo, or PKScreener. NSE data is downloaded
by each user from NSE's public website for personal use; check NSE's terms before
redistributing it.
