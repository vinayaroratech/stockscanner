"""Event-study backtest: what happened after each scan signal?

For every bar t (after a warm-up), the scan sees only data up to and including
bar t (no look-ahead). A signal at the close of t is entered at the OPEN of
t+1 and exited at the CLOSE of t+h. Returns are net of a round-trip cost.
Each scan's average is compared with a baseline: the average return of
entering on *any* bar of the same stocks over the same dates.

Caveats (also printed by the CLI): signals on consecutive days overlap and are
not independent; the universe is today's constituents (survivorship bias);
results are for a limited period and say nothing certain about the future.
"""
from __future__ import annotations

import pandas as pd

from .scans import get_scans

WARMUP = 260          # enough history for the 252-bar breakout scan
WINDOW = 300          # bars handed to a scan (bounds cost per call)
HORIZONS = (1, 5, 10)


def _forward_returns(df: pd.DataFrame, horizons, cost: float) -> pd.DataFrame:
    """Row t: net return entering at open[t+1], exiting at close[t+h]."""
    entry = df["Open"].shift(-1)
    out = {}
    for h in horizons:
        out[h] = df["Close"].shift(-h) / entry - 1 - cost
    return pd.DataFrame(out, index=df.index)


def _one_symbol(symbol, df, scan_names, horizons, cost, params):
    """Signals and baseline returns for a single stock (runs in a worker process)."""
    if len(df) <= WARMUP + 1:
        return [], None
    scans = get_scans(scan_names)
    fwd = _forward_returns(df, horizons, cost)
    rows = []
    for t in range(WARMUP, len(df) - 1):
        window = df.iloc[max(0, t + 1 - WINDOW): t + 1]
        for s in scans:
            try:
                hit = s.run(window, **params.get(s.name, {}))
            except Exception:
                hit = None
            if hit is not None:
                rows.append({"symbol": symbol, "date": df.index[t], "scan": s.name,
                             **{f"r{h}": fwd.iloc[t][h] for h in horizons}})
    return rows, fwd.iloc[WARMUP:]


def collect_signals(data: dict[str, pd.DataFrame], scan_names: list[str],
                    horizons=HORIZONS, cost_bps: float = 20.0,
                    params: dict[str, dict] | None = None, workers: int = 1):
    """Return (signals, baseline): signals has one row per (symbol, date, scan, horizon cols);
    baseline has forward returns for every bar of every stock.

    workers > 1 spreads stocks over processes. Only built-in scans exist in worker processes,
    so scans registered at runtime (for example in tests) need workers=1.
    """
    get_scans(scan_names)  # fail fast on unknown names
    params = params or {}
    cost = cost_bps / 10_000
    args = [(s, df, scan_names, horizons, cost, params) for s, df in data.items()]
    if workers > 1 and len(args) > 1:
        from concurrent.futures import ProcessPoolExecutor
        with ProcessPoolExecutor(max_workers=workers) as ex:
            results = list(ex.map(_one_symbol_star, args, chunksize=1))
    else:
        results = [_one_symbol(*a) for a in args]
    sig_rows = [r for rows, _ in results for r in rows]
    base_frames = [b for _, b in results if b is not None]
    signals = pd.DataFrame(sig_rows)
    baseline = pd.concat(base_frames) if base_frames else pd.DataFrame(columns=list(horizons))
    return signals, baseline


def _one_symbol_star(a):
    return _one_symbol(*a)


def summarize(signals: pd.DataFrame, baseline: pd.DataFrame, horizons=HORIZONS,
              min_signals: int = 30) -> pd.DataFrame:
    """One row per (scan, horizon). Returns in percent."""
    rows = []
    scans = signals["scan"].unique() if not signals.empty else []
    for name in scans:
        sub = signals[signals["scan"] == name]
        for h in horizons:
            r = sub[f"r{h}"].dropna()
            b = baseline[h].dropna()
            if r.empty or b.empty:
                continue
            rows.append({
                "scan": name, "horizon": f"{h}d", "signals": len(r),
                "stocks": sub.loc[r.index, "symbol"].nunique(),
                "win_rate": round((r > 0).mean() * 100, 1),
                "avg_ret": round(r.mean() * 100, 2),
                "median_ret": round(r.median() * 100, 2),
                "baseline_avg": round(b.mean() * 100, 2),
                "excess": round((r.mean() - b.mean()) * 100, 2),
                "worst": round(r.min() * 100, 1),
                "low_sample": len(r) < min_signals,
            })
    return pd.DataFrame(rows)
