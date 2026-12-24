"""Data quality checks for adjusted daily bars.

Each check returns Issue rows so they can be printed, saved, or failed on in CI.
A jump left after adjustment usually means a corporate action the parser didn't
recognise (rights issue, demerger, unusual wording), so it is worth a look before
trusting any scan on that stock.
"""
from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

JUMP_PCT = 40.0          # close-to-close move that needs explaining
STALE_DAYS = 5           # trading days behind the latest date


@dataclass(frozen=True)
class Issue:
    symbol: str
    check: str
    date: str
    detail: str


def check_frame(symbol: str, df: pd.DataFrame, panel_dates: pd.DatetimeIndex | None = None) -> list[Issue]:
    out: list[Issue] = []
    if df.empty:
        return [Issue(symbol, "no_data", "", "no rows")]

    def add(check: str, idx, detail: str) -> None:
        out.append(Issue(symbol, check, str(pd.Timestamp(idx).date()) if idx is not None else "", detail))

    if df.index.has_duplicates:
        for d in df.index[df.index.duplicated()]:
            add("duplicate_date", d, "more than one row")
    if not df.index.is_monotonic_increasing:
        add("unsorted", None, "dates are not in ascending order")

    o, h, l, c = df["Open"], df["High"], df["Low"], df["Close"]
    for d in df.index[(df[["Open", "High", "Low", "Close"]] <= 0).any(axis=1)]:
        add("nonpositive_price", d, "price <= 0")
    body_hi, body_lo = pd.concat([o, c], axis=1).max(axis=1), pd.concat([o, c], axis=1).min(axis=1)
    bad = (h < body_hi - 1e-9) | (l > body_lo + 1e-9)
    for d in df.index[bad]:
        add("ohlc_inconsistent", d, f"O={o[d]} H={h[d]} L={l[d]} C={c[d]}")

    ret = c.pct_change() * 100
    for d in ret.index[ret.abs() > JUMP_PCT]:
        prev = c.shift(1)[d]
        add("big_jump", d, f"close {prev:g} -> {c[d]:g} ({ret[d]:+.1f}%): missing split/bonus/demerger?")

    zero = int((df["Volume"] <= 0).sum())
    if zero:
        add("zero_volume", None, f"{zero} day(s) with no trades")

    if panel_dates is not None and len(panel_dates):
        life = panel_dates[(panel_dates >= df.index[0]) & (panel_dates <= df.index[-1])]
        gaps = life.difference(df.index)
        if len(gaps):
            add("missing_days", None, f"{len(gaps)} trading day(s) with no row, e.g. "
                + ", ".join(str(g.date()) for g in gaps[:3]))
        behind = int((panel_dates > df.index[-1]).sum())
        if behind >= STALE_DAYS:
            add("stale", df.index[-1], f"last bar is {behind} trading days old (suspended or delisted?)")
    return out


def check_all(data: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Run every check on every symbol; one row per issue."""
    panel = pd.DatetimeIndex(sorted(set().union(*(df.index for df in data.values())))) if data else None
    rows = [i.__dict__ for sym, df in data.items() for i in check_frame(sym, df, panel)]
    return pd.DataFrame(rows, columns=["symbol", "check", "date", "detail"])
