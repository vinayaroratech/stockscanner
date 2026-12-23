# stockscanner

[![CI](https://github.com/vinayaroratech/stockscanner/actions/workflows/ci.yml/badge.svg)](https://github.com/vinayaroratech/stockscanner/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue.svg)

**An open-source technical stock scanner for NSE India equities, with honest backtests.**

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
  data/         price download + cache, symbol universes
  indicators.py RSI, MACD, ATR, Bollinger, Keltner, CCI, MFI, Aroon, PSAR, SuperTrend, Ichimoku...
  scans/        one module per scan group; @scan registers a function
  engine.py     runs scans over a universe
  backtest.py   event-study backtest
  config.py     YAML configuration
  cli.py        command-line interface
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
- [ ] NSE official daily data (bhavcopy), corporate-action adjustment, holiday calendar
- [ ] Free daily pipeline on GitHub Actions
- [ ] Public results dashboard (GitHub Pages) and Telegram alerts
- [ ] Liquidity, relative-strength and market-regime filters
- [ ] Walk-forward and portfolio-level backtests
- [ ] PyPI release

## License

[MIT](LICENSE). Not affiliated with NSE, Yahoo, or PKScreener.
