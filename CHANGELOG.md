# Changelog

All notable changes are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added
- NSE official daily data as the default source: full bhavcopies (with delivery %) are
  downloaded into a local Parquet store, one file per year, and kept up to date automatically.
- Split, bonus and consolidation adjustment from NSE's corporate-action announcements,
  applied when data is read (raw prices are stored as published).
- NSE trading calendar with cached holidays; closed days are remembered and never re-requested.
- Data quality checks: OHLC consistency, unexplained jumps, missing days, stale symbols,
  zero-volume days.
- `stockscanner data update | check | info`, the `--source nse|yahoo` flag and the
  `data_source` config key.
- `stockscanner daily`: updates NSE data, runs every scan and writes versioned JSON/CSV
  results, a quality report and a Markdown summary.
- Daily GitHub Actions workflow that publishes results to the `data` branch, with the
  NSE price store kept in the Actions cache.
- Results dashboard (`dashboard/`), deployed to GitHub Pages with the latest results by
  the new `pages.yml` workflow: stocks by number of scans matched, scan filters with
  "match all", per-scan details, chart links, past sessions and CSV download.
- `stockscanner alert`: a Telegram digest of the daily results, sent by the daily
  workflow when a new session is published and the bot secrets are set.
- Release workflow: pushing a `v*` tag publishes to PyPI with trusted publishing and
  creates a GitHub release from the changelog.
- Each scan now has a category (its module), included in the daily results.
- `vcp_setup`: a VCP base still forming just below its pivot, for a watch list.
- Dashboard: previous/next session buttons and ←/→ keys, disabled at the oldest and
  latest session, and a "Back to latest" button on earlier sessions.
- Setup guide (`docs/SETUP.md`: every repository setting, secret and variable, forks,
  Telegram step by step, troubleshooting) and dashboard guide (`docs/DASHBOARD.md`).
- More universes from NSE index files: nifty100/200, niftynext50, midcap and smallcap
  indices, and `all` listed EQ stocks.

### Fixed

- `vcp_minervini` matched stale bases and down days: on 29 Dec 2026 it flagged HAL on a
  -3.4% high-volume red candle, weeks after HAL had left the base. It now matches only the
  breakout day itself: a first close above the pivot (at most 5% above), a green candle
  closing in the upper half of its range, and volume at least 1.5x the 50-day average.
  The base must keep tightening into the current pullback, with volume drying up.
- The README said 46 scans; there are 45.
- The warning sign and rupee symbols in the README were double-encoded.
- A non-JSON reply from NSE's website API (bot protection, expired cookies) is retried
  with fresh cookies and no longer crashes the update. If corporate actions still can't
  be fetched, the daily report carries a warning that prices may be unadjusted, and the
  next run republishes once they are available.

## [0.1.0] - 2026-12-23

### Added
- 46 technical scans across breakouts, momentum, trend, volume, patterns and candlesticks.
- Indicators in pure pandas/NumPy: RSI, MACD, ATR, Bollinger, Keltner, CCI, MFI, Aroon,
  Parabolic SAR, SuperTrend, Ichimoku, ATR trailing stop, swing points.
- Event-study backtest with next-open entry, trading costs, a baseline comparison,
  low-sample flags and multi-process execution.
- YAML configuration with validation and `stockscanner init-config`.
- CLI commands: `list`, `scan`, `backtest`, `init-config`.
- Yahoo Finance daily data with a per-symbol Parquet cache; Nifty 50 and Nifty 500 universes.
