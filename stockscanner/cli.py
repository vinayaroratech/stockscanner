"""Command line interface.

    stockscanner list
    stockscanner scan --scans breakout52w,volume_spike
    stockscanner backtest --scans volume_spike --horizon 10
    stockscanner init-config            # writes stockscanner.yaml with every default

Settings come from the config file (see config.py); command-line flags override it.
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from rich.console import Console
from rich.table import Table

from . import __version__
from .config import DEFAULT_FILE, Config, ConfigError, default_config_yaml, load_config
from .data.provider import fetch_history
from .data.universe import load_universe
from .engine import run_scans
from .scans import REGISTRY

console = Console()


def _split(s: str | None) -> list[str]:
    return [x.strip() for x in s.split(",") if x.strip()] if s else []


def _build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="stockscanner",
                                 description="Technical stock scanner for NSE India equities")
    ap.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    ap.add_argument("--config", help=f"path to a YAML config (default: ./{DEFAULT_FILE} if present)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("list", help="list available scans")

    ic = sub.add_parser("init-config", help=f"write a {DEFAULT_FILE} with every default value")
    ic.add_argument("--path", default=DEFAULT_FILE)
    ic.add_argument("--force", action="store_true", help="overwrite an existing file")

    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--universe", help="nifty50 | nifty500")
    common.add_argument("--symbols", help="comma-separated NSE symbols (overrides --universe)")
    common.add_argument("--scans", help="comma-separated scan names (default: all, or the config's list)")
    common.add_argument("--period", help="history to download, e.g. 2y or 5y")
    common.add_argument("--cache-dir", help="where downloaded data is cached")
    common.add_argument("--refresh", action="store_true", help="ignore the cache and re-download")

    p = sub.add_parser("scan", parents=[common], help="run scans on the latest data")
    p.add_argument("--all", action="store_true", help="a stock must match ALL listed scans")
    p.add_argument("--csv", help="write results to this CSV path")

    b = sub.add_parser("backtest", parents=[common], help="forward returns after each scan's signals")
    b.add_argument("--cost-bps", type=float, help="round-trip cost in basis points")
    b.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 1),
                   help="processes to use (default: CPU count - 1)")
    b.add_argument("--horizon", type=int, choices=[1, 5, 10],
                   help="show only this horizon (days), sorted by excess return")
    b.add_argument("--csv", help="write the full summary to this CSV path")
    return ap


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)

    if args.cmd == "list":
        for s in REGISTRY.values():
            console.print(f"[bold]{s.name:20}[/bold] {s.description}")
        return 0

    if args.cmd == "init-config":
        path = Path(args.path)
        if path.exists() and not args.force:
            console.print(f"[red]{path} already exists (use --force to overwrite).[/red]")
            return 1
        path.write_text(default_config_yaml(), encoding="utf-8")
        console.print(f"Wrote {path}")
        return 0

    try:
        cfg = load_config(args.config)
        names = _split(args.scans) or cfg.scans or list(REGISTRY)
        unknown = [n for n in names if n not in REGISTRY]
        if unknown:
            raise ConfigError(f"unknown scan(s): {', '.join(unknown)} (see `stockscanner list`)")
    except ConfigError as e:
        console.print(f"[red]Config error:[/red] {e}")
        return 2

    if args.cmd == "backtest":
        return _backtest(args, cfg, names)
    return _scan(args, cfg, names)


def _load_data(args, cfg: Config, period: str):
    cache_dir = Path(args.cache_dir) if args.cache_dir else cfg.cache_dir
    symbols = _split(args.symbols) or load_universe(args.universe or cfg.universe, cache_dir)
    console.print(f"Loading {len(symbols)} symbols ({period})...")
    data, failed = fetch_history(symbols, cache_dir, period=period, refresh=args.refresh)
    if failed:
        console.print(f"[yellow]No data for {len(failed)}: {', '.join(failed[:15])}"
                      f"{'...' if len(failed) > 15 else ''}[/yellow]")
    return data


def _scan(args, cfg: Config, names: list[str]) -> int:
    data = _load_data(args, cfg, args.period or cfg.period)
    if not data:
        console.print("[red]No data downloaded.[/red]")
        return 1

    asof = max(df.index[-1] for df in data.values()).date()
    res = run_scans(data, names, mode="all" if args.all else "any", params=cfg.scan_params)
    console.print(f"Scanned {len(data)} stocks as of {asof}: {len(res)} result(s)")
    if res.empty:
        return 0

    table = Table(show_lines=False)
    table.add_column("symbol", no_wrap=True)
    table.add_column("scan")
    table.add_column("close", justify="right")
    table.add_column("details")
    for _, row in res.iterrows():
        details = "  ".join(f"{k}={v}" for k, v in row.items()
                            if k not in ("symbol", "scans", "close") and str(v) != "nan")
        table.add_row(row["symbol"], row["scans"], str(row["close"]), details)
    console.print(table)
    if args.csv:
        res.to_csv(args.csv, index=False)
        console.print(f"Saved {args.csv}")
    return 0


def _backtest(args, cfg: Config, names: list[str]) -> int:
    from .backtest import HORIZONS, collect_signals, summarize

    cost = args.cost_bps if args.cost_bps is not None else cfg.cost_bps
    data = _load_data(args, cfg, args.period or cfg.backtest_period)
    if not data:
        console.print("[red]No data downloaded.[/red]")
        return 1

    console.print(f"Backtesting {len(names)} scan(s) on {len(data)} stocks...")
    signals, baseline = collect_signals(data, names, cost_bps=cost, params=cfg.scan_params,
                                        workers=args.workers)
    summ = summarize(signals, baseline, HORIZONS)
    if summ.empty:
        console.print("No signals found (or too little history; need >260 bars).")
        return 0
    if args.csv:
        summ.to_csv(args.csv, index=False)
    if args.horizon:
        summ = summ[summ["horizon"] == f"{args.horizon}d"].sort_values("excess", ascending=False)

    table = Table(title=f"Forward returns % (entry next open, cost {cost:g} bps)")
    for c in ["scan", "horizon", "signals", "stocks", "win_rate", "avg_ret", "median_ret",
              "baseline_avg", "excess", "worst"]:
        table.add_column(c, justify="left" if c in ("scan", "horizon") else "right")
    for _, r in summ.iterrows():
        mark = " *" if r["low_sample"] else ""
        style = "dim" if r["low_sample"] else None
        table.add_row(r["scan"] + mark, r["horizon"], str(r["signals"]), str(r["stocks"]),
                      str(r["win_rate"]), str(r["avg_ret"]), str(r["median_ret"]),
                      str(r["baseline_avg"]), str(r["excess"]), str(r["worst"]), style=style)
    console.print(table)
    console.print("[dim]* fewer than 30 signals: too few to conclude anything. 'excess' = avg_ret "
                  "minus the average of entering on any day. Overlapping signals aren't independent, "
                  "and the universe is today's constituents (survivorship bias).[/dim]")
    if args.csv:
        console.print(f"Saved {args.csv}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
