# Changelog

All notable changes are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/).

## [Unreleased]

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
