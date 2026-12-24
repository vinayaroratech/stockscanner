"""The daily job: update NSE data, run every scan, and write the results as files.

Used by the GitHub Actions pipeline, and usable anywhere:

    stockscanner daily --out site-data --cache-dir site-data

Layout written under ``out``::

    results/latest.json              newest results (what dashboards and alerts read)
    results/YYYY/YYYY-MM-DD.json     one file per trading day, kept as history
    results/latest.csv               the same matches as a flat table
    results/index.json               list of available dates
    quality/latest.json              data quality issues for the universe
    summary.md                       short Markdown report (used as the Actions run summary)

The JSON is versioned by ``schema``; fields are only added, never renamed, within a version.
"""
from __future__ import annotations

import datetime as dt
import json
import math
from pathlib import Path
from typing import Any

import pandas as pd

from . import __version__
from .data.quality import check_all
from .data.sources import update_nse
from .data.store import load_history
from .data.universe import load_universe
from .engine import run_scans
from .scans import REGISTRY

SCHEMA = 1


def _clean(v: Any) -> Any:
    """JSON-safe values: NaN/inf -> None, numpy scalars -> Python, floats rounded."""
    if isinstance(v, dict):
        return {k: _clean(x) for k, x in v.items()}
    if isinstance(v, list | tuple):
        return [_clean(x) for x in v]
    if hasattr(v, "item"):                       # numpy scalar
        v = v.item()
    if isinstance(v, float):
        return None if not math.isfinite(v) else round(v, 4)
    if isinstance(v, pd.Timestamp | dt.date):
        return v.isoformat()[:10]
    return v


def _snapshot(df: pd.DataFrame) -> dict[str, Any]:
    """Context shown next to every match: price, change, volume vs average, delivery."""
    c, v = df["Close"], df["Volume"]
    avg_vol = v.iloc[-21:-1].mean() if len(v) > 21 else float("nan")
    return {
        "close": float(c.iloc[-1]),
        "change_pct": float((c.iloc[-1] / c.iloc[-2] - 1) * 100) if len(c) > 1 else None,
        "volume": float(v.iloc[-1]),
        "volume_ratio": float(v.iloc[-1] / avg_vol) if avg_vol and avg_vol > 0 else None,
        "deliv_pct": float(df["DelivPct"].iloc[-1]) if "DelivPct" in df else None,
    }


def build_report(data: dict[str, pd.DataFrame], scan_names: list[str], universe: str,
                 symbols: list[str], missing: list[str], expected: dt.date | None,
                 params: dict | None = None, now: dt.datetime | None = None,
                 warnings: list[str] | None = None,
                 ) -> tuple[dict[str, Any], pd.DataFrame]:
    """(report, quality issues). Only symbols with a bar on the latest date are scanned."""
    as_of = max(df.index[-1] for df in data.values()).date()
    current = {s: df for s, df in data.items() if df.index[-1].date() == as_of}
    hits = run_scans(current, scan_names, mode="any", params=params)
    matches = []
    for _, row in hits.iterrows():
        details = {k: v for k, v in row.items() if k not in ("symbol", "scans")
                   and not (isinstance(v, float) and math.isnan(v))}
        details.pop("close", None)
        matches.append({"symbol": row["symbol"], "scan": row["scans"], **_snapshot(current[row["symbol"]]),
                        "details": details})
    counts = hits["scans"].value_counts().to_dict() if not hits.empty else {}
    issues = check_all(data)
    return _clean({
        "schema": SCHEMA,
        "generated_at": (now or dt.datetime.now(dt.UTC)).astimezone(dt.UTC).isoformat(timespec="seconds"),
        "version": __version__,
        "source": "nse",
        "as_of": as_of,
        "expected_session": expected,
        "stale": bool(expected and as_of < expected),
        "warnings": list(warnings or []),
        "universe": universe,
        "symbols": len(symbols),
        "scanned": len(current),
        "missing_symbols": sorted(missing),
        "not_current": sorted(set(data) - set(current)),
        "scans": {n: {"description": REGISTRY[n].description, "category": REGISTRY[n].category,
                      "count": int(counts.get(n, 0))}
                  for n in scan_names},
        "matches": sorted(matches, key=lambda m: (m["scan"], m["symbol"])),
        "quality": {"issues": len(issues), "by_check": issues["check"].value_counts().to_dict()},
    }), issues


def summary_markdown(report: dict[str, Any], top: int = 15) -> str:
    lines = [f"## stockscanner: {report['universe']} as of {report['as_of']}", ""]
    if report["stale"]:
        lines += [f"> **Warning:** data is older than the expected session "
                  f"({report['expected_session']}). NSE may not have published it yet.", ""]
    for w in report.get("warnings", []):
        lines += [f"> **Warning:** {w}", ""]
    lines += [f"{len(report['matches'])} matches across {report['scanned']} stocks; "
              f"{report['quality']['issues']} data quality issue(s).", "",
              "| scan | matches | top symbols |", "|---|---:|---|"]
    by_scan: dict[str, list[str]] = {}
    for m in report["matches"]:
        by_scan.setdefault(m["scan"], []).append(m["symbol"])
    for name, info in sorted(report["scans"].items(), key=lambda kv: -kv[1]["count"]):
        if info["count"]:
            syms = by_scan.get(name, [])
            more = f" +{len(syms) - top}" if len(syms) > top else ""
            lines.append(f"| `{name}` | {info['count']} | {', '.join(syms[:top])}{more} |")
    lines += ["", "_Not investment advice. See DISCLAIMER.md._", ""]
    return "\n".join(lines)


def write_outputs(report: dict[str, Any], issues: pd.DataFrame, out: Path, keep_days: int = 400) -> Path:
    """Write every output file; daily files older than `keep_days` calendar days are deleted."""
    out = Path(out)
    day = report["as_of"]
    res = out / "results"
    (res / day[:4]).mkdir(parents=True, exist_ok=True)
    text = json.dumps(report, separators=(",", ":"), ensure_ascii=False)
    (res / day[:4] / f"{day}.json").write_text(text, encoding="utf-8")
    (res / "latest.json").write_text(text, encoding="utf-8")
    cutoff = (dt.date.fromisoformat(day) - dt.timedelta(days=keep_days)).isoformat()
    for old in res.glob("[0-9][0-9][0-9][0-9]/*.json"):
        if old.stem < cutoff:
            old.unlink()
    flat = pd.DataFrame([{k: v for k, v in m.items() if k != "details"}
                         | {"details": json.dumps(m["details"])} for m in report["matches"]])
    flat.to_csv(res / "latest.csv", index=False)
    dates = sorted((p.stem for p in res.glob("[0-9][0-9][0-9][0-9]/*.json")), reverse=True)
    (res / "index.json").write_text(json.dumps({"dates": dates}, indent=1), encoding="utf-8")
    (out / "quality").mkdir(exist_ok=True)
    (out / "quality" / "latest.json").write_text(
        json.dumps({"as_of": day, "issues": _clean(issues.to_dict("records"))}, indent=1), encoding="utf-8")
    (out / "summary.md").write_text(summary_markdown(report), encoding="utf-8")
    (out / "README.md").write_text(DATA_README, encoding="utf-8")
    return res / "latest.json"


DATA_README = """\
# stockscanner data

Written by the daily GitHub Actions job of
[stockscanner](https://github.com/vinayaroratech/stockscanner). This branch is replaced
by a single fresh commit every day, so it carries no history.

| Path | Contents |
|---|---|
| `results/latest.json` | Newest scan results (schema documented in `stockscanner/daily.py`) |
| `results/latest.csv` | The same matches as a flat table |
| `results/YYYY/YYYY-MM-DD.json` | Results for each trading day of the last year |
| `quality/latest.json` | Data quality issues |

Results are computed from NSE's official end-of-day data, adjusted for splits and
bonuses. The raw price files are not republished here. Not investment advice.
"""


def run_daily(cache_dir: Path, out: Path, universe: str = "nifty500", scan_names: list[str] | None = None,
              period: str = "2y", params: dict | None = None, update: bool = True,
              skip_if_current: bool = False, progress=None, log=print,
              now: dt.datetime | None = None) -> dict[str, Any]:
    """Update data, scan, write outputs. Raises RuntimeError when there is no data at all.

    With `skip_if_current`, nothing is rewritten when the existing results already cover
    the expected session for the same universe (the returned report has "skipped": True)."""
    expected = None
    warnings: list[str] = []
    if update:
        stats = update_nse(cache_dir, period, progress=progress, now=now)
        expected = stats["end"]
        if stats["errors"]:
            log(f"{len(stats['errors'])} day(s) failed to download, e.g. {stats['errors'][0]}")
        if stats.get("actions_error"):
            log(f"corporate actions not refreshed: {stats['actions_error']}")
            if stats.get("action_events"):
                warnings.append(f"NSE corporate actions could not be refreshed; split/bonus adjustments "
                                f"use the {stats['action_events']} events already cached.")
            else:
                warnings.append("NSE corporate actions could not be fetched, so prices are NOT adjusted "
                                "for splits or bonuses. Results for stocks with a recent split or bonus "
                                "may be wrong.")
    latest = Path(out) / "results" / "latest.json"
    if skip_if_current and expected and latest.exists():
        prev = json.loads(latest.read_text(encoding="utf-8"))
        fixed = bool(prev.get("warnings")) and not warnings     # e.g. adjustments now available
        if prev.get("as_of") == expected.isoformat() and prev.get("universe") == universe and not fixed:
            log(f"results for {expected} are already published; nothing to do")
            return {**prev, "skipped": True}
    symbols = load_universe(universe, cache_dir)
    data, missing = load_history(symbols, cache_dir, period=period)
    if not data:
        raise RuntimeError("no NSE data in the store; is nseindia.com reachable from here?")
    report, issues = build_report(data, scan_names or list(REGISTRY), universe, symbols, missing,
                                  expected, params, now, warnings)
    write_outputs(report, issues, out)
    log(f"as of {report['as_of']}: {len(report['matches'])} matches, "
        f"{report['quality']['issues']} quality issue(s){' (STALE)' if report['stale'] else ''}")
    return report
