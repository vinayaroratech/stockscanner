"""Command line interface.

    stockscanner list
    stockscanner scan --scans breakout52w,volume_spike
    stockscanner backtest --scans volume_spike --horizon 10
    stockscanner init-config            # writes stockscanner.yaml with every default
    stockscanner data update            # download NSE bhavcopies + corporate actions
    stockscanner data check             # data quality report
    stockscanner data info
    stockscanner daily --out site       # the pipeline job: update, scan, write results
    stockscanner alert --results site/results/latest.json --dry-run

Settings come from the config file (see config.py); command-line flags override it.
"""
from __future__ import annotations

import argparse
import os
import sys
from contextlib import contextmanager
from pathlib import Path

from rich.console import Console
from rich.progress import BarColumn, MofNCompleteColumn, Progress, TextColumn, TimeRemainingColumn
from rich.table import Table

from . import __version__
from .config import DEFAULT_FILE, Config, ConfigError, default_config_yaml, load_config
from .data.sources import SOURCES, get_history
from .data.universe import load_universe, universe_names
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

    data_opts = argparse.ArgumentParser(add_help=False)
    data_opts.add_argument("--universe", help=" | ".join(universe_names()))
    data_opts.add_argument("--symbols", help="comma-separated NSE symbols (overrides --universe)")
    data_opts.add_argument("--period", help="history to use, e.g. 2y or 5y")
    data_opts.add_argument("--cache-dir", help="where downloaded data is stored")
    data_opts.add_argument("--source", choices=SOURCES, help="data source (default: config, else nse)")

    common = argparse.ArgumentParser(add_help=False, parents=[data_opts])
    common.add_argument("--scans", help="comma-separated scan names (default: all, or the config's list)")
    common.add_argument("--refresh", action="store_true",
                        help="re-download (yahoo) or re-fetch corporate actions (nse)")
    common.add_argument("--no-update", action="store_true",
                        help="nse: use the stored data as is, without downloading new days")

    d = sub.add_parser("data", help="manage the local NSE data store")
    dsub = d.add_subparsers(dest="data_cmd", required=True)
    du = dsub.add_parser("update", parents=[data_opts],
                         help="download missing bhavcopies and corporate actions")
    du.add_argument("--refresh-actions", action="store_true", help="re-fetch all corporate actions")
    dc = dsub.add_parser("check", parents=[data_opts], help="report data quality issues")
    dc.add_argument("--csv", help="write every issue to this CSV path")
    dsub.add_parser("info", parents=[data_opts], help="what is stored locally")

    dy = sub.add_parser("daily", parents=[data_opts],
                        help="update NSE data, run scans, write JSON/CSV results (the pipeline job)")
    dy.add_argument("--out", required=True, help="directory to write results/ and quality/ into")
    dy.add_argument("--scans", help="comma-separated scan names (default: all, or the config's list)")
    dy.add_argument("--no-update", action="store_true", help="use the stored data as is")
    dy.add_argument("--skip-if-current", action="store_true",
                    help="do nothing if --out already has results for the latest session")
    dy.add_argument("--fail-on-stale", action="store_true",
                    help="exit with code 3 if NSE has not published the latest session yet")

    al = sub.add_parser("alert", help="send the daily results to Telegram "
                                      "(TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID from the environment)")
    al.add_argument("--results", required=True, help="path to a results JSON written by `daily`")
    al.add_argument("--scans", help="comma-separated scans to include (default: all with matches)")
    al.add_argument("--top", type=int, default=10, help="symbols listed per scan (default 10)")
    al.add_argument("--dashboard", help="dashboard URL to link at the end of the message")
    al.add_argument("--dry-run", action="store_true", help="print the messages instead of sending them")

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

    if args.cmd == "alert":
        return _alert(args)

    try:
        cfg = load_config(args.config)
    except ConfigError as e:
        console.print(f"[red]Config error:[/red] {e}")
        return 2
    if args.cmd == "data":
        return _data(args, cfg)
    if args.cmd == "daily":
        return _daily(args, cfg)

    try:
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


@contextmanager
def _progress(label: str):
    """Yields a callback(i, n, day) that drives a progress bar, shown only once work starts."""
    bar = Progress(TextColumn("{task.description}"), BarColumn(), MofNCompleteColumn(),
                   TimeRemainingColumn(), console=console, transient=True)
    state: dict = {}

    def cb(i: int, n: int, day) -> None:
        if "task" not in state:
            bar.start()
            state["task"] = bar.add_task(label, total=n)
        bar.update(state["task"], completed=i - 1, description=f"{label} {day}")

    try:
        yield cb
    finally:
        if "task" in state:
            bar.stop()


def _cache_dir(args, cfg: Config) -> Path:
    return Path(args.cache_dir) if args.cache_dir else cfg.cache_dir


def _symbols(args, cfg: Config) -> list[str]:
    return _split(args.symbols) or load_universe(args.universe or cfg.universe, _cache_dir(args, cfg))


def _load_data(args, cfg: Config, period: str):
    cache_dir = _cache_dir(args, cfg)
    symbols = _symbols(args, cfg)
    source = args.source or cfg.data_source
    console.print(f"Loading {len(symbols)} symbols ({period}, source: {source})...")
    with _progress("Downloading NSE bhavcopy") as cb:
        data, failed = get_history(symbols, cache_dir, period=period, source=source,
                                   refresh=args.refresh, update=not args.no_update, progress=cb,
                                   log=lambda m: console.print(f"[yellow]{m}[/yellow]"))
    if failed:
        console.print(f"[yellow]No data for {len(failed)}: {', '.join(failed[:15])}"
                      f"{'...' if len(failed) > 15 else ''}[/yellow]")
    return data


def _data(args, cfg: Config) -> int:
    from .data.quality import check_all
    from .data.sources import update_nse
    from .data.store import BhavStore, load_history

    cache_dir = _cache_dir(args, cfg)
    period = args.period or cfg.backtest_period
    store = BhavStore(cache_dir)

    if args.data_cmd == "update":
        with _progress("Downloading NSE bhavcopy") as cb:
            st = update_nse(cache_dir, period, progress=cb, refresh_actions=args.refresh_actions)
        console.print(f"Up to {st['end']}: {st['added']} new day(s), {st['no_file']} closed day(s) "
                      f"skipped, {len(st['errors'])} error(s).")
        for err in st["errors"][:10]:
            console.print(f"[yellow]  {err}[/yellow]")
        if st.get("actions_error"):
            console.print(f"[yellow]Corporate actions not refreshed: {st['actions_error']}[/yellow]")
        elif "actions" in st:
            console.print(f"{st['actions']} split/bonus events stored.")
            for r in st.get("unparsed_actions", [])[:10]:
                console.print(f"[yellow]  not understood: {r.get('symbol')} {r.get('exDate')} "
                              f"{r.get('subject')}[/yellow]")
        return 1 if st["errors"] and not st["added"] else 0

    if args.data_cmd == "info":
        years, last = store.years(), store.last_date()
        if not years:
            console.print("No NSE data stored yet. Run `stockscanner data update`.")
            return 0
        days = store.dates()
        from .data.corporate_actions import CorporateActionStore
        ca = CorporateActionStore(cache_dir)
        console.print(f"Store: {store.root}\nTrading days: {len(days)} ({min(days)} to {last})\n"
                      f"Years: {', '.join(map(str, years))}\n"
                      f"Split/bonus events: {len(ca.load())} (fetched {ca.last_fetch()})")
        return 0

    # check
    if store.last_date() is None:
        console.print("No NSE data stored yet. Run `stockscanner data update`.")
        return 1
    symbols = _symbols(args, cfg)
    data, failed = load_history(symbols, cache_dir, period=period)
    issues = check_all(data)
    for s in failed:
        issues.loc[len(issues)] = [s, "no_data", "", "symbol not found in the store"]
    if issues.empty:
        console.print(f"[green]No issues in {len(data)} symbols.[/green]")
        return 0
    counts = issues["check"].value_counts()
    console.print(f"{len(issues)} issue(s) in {issues['symbol'].nunique()} of {len(symbols)} symbols: "
                  + ", ".join(f"{k}={v}" for k, v in counts.items()))
    table = Table()
    for c in issues.columns:
        table.add_column(c)
    for _, r in issues.head(50).iterrows():
        table.add_row(*map(str, r))
    console.print(table)
    if len(issues) > 50:
        console.print(f"[dim]... {len(issues) - 50} more (use --csv)[/dim]")
    if args.csv:
        issues.to_csv(args.csv, index=False)
        console.print(f"Saved {args.csv}")
    return 0


def _daily(args, cfg: Config) -> int:
    from .daily import run_daily

    names = _split(args.scans) or cfg.scans or list(REGISTRY)
    unknown = [n for n in names if n not in REGISTRY]
    if unknown:
        console.print(f"[red]Config error:[/red] unknown scan(s): {', '.join(unknown)}")
        return 2
    if (args.source or cfg.data_source) != "nse":
        console.print("[red]`daily` publishes NSE data only; drop --source yahoo.[/red]")
        return 2
    in_actions = bool(os.environ.get("GITHUB_ACTIONS"))

    def log(msg: str) -> None:
        if in_actions:      # one unwrapped line, or GitHub cuts the annotation short
            print("::warning::" + msg.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A"),
                  flush=True)
        else:
            console.print(f"[yellow]{msg}[/yellow]", highlight=False)

    try:
        with _progress("Downloading NSE bhavcopy") as cb:
            report = run_daily(_cache_dir(args, cfg), Path(args.out), args.universe or cfg.universe, names,
                               args.period or cfg.period, cfg.scan_params, update=not args.no_update,
                               skip_if_current=args.skip_if_current,
                               progress=None if in_actions else cb, log=log)
    except RuntimeError as e:
        console.print(f"[red]{e}[/red]")
        return 1
    if report["stale"]:
        log(f"Data is as of {report['as_of']}, but the {report['expected_session']} session should "
            "be available. NSE may not have published it yet.")
        if args.fail_on_stale:
            return 3
    return 0


def _alert(args) -> int:
    import json

    from .alerts import AlertError, format_alert, send_telegram

    try:
        report = json.loads(Path(args.results).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        console.print(f"[red]Can't read {args.results}: {e}[/red]")
        return 1
    scans = _split(args.scans) or None
    unknown = [n for n in scans or [] if n not in report.get("scans", {})]
    if unknown:
        console.print(f"[red]Unknown scan(s): {', '.join(unknown)}[/red]")
        return 2
    messages = format_alert(report, scans, top=args.top, dashboard_url=args.dashboard)
    if args.dry_run:
        print("\n\n---\n\n".join(messages))
        return 0
    try:
        send_telegram(os.environ.get("TELEGRAM_BOT_TOKEN", ""), os.environ.get("TELEGRAM_CHAT_ID", ""),
                      messages)
    except AlertError as e:
        console.print(f"[red]Telegram alert failed: {e}[/red]")
        return 1
    console.print(f"Sent {len(messages)} Telegram message(s) for {report['as_of']}.")
    return 0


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
