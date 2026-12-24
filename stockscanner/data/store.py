"""Local store of NSE bhavcopies: one Parquet file per year under <cache>/nse/bhav/.

Rows are raw (unadjusted) prices exactly as NSE published them. Adjustment for splits
and bonuses happens when data is read (`load_history`), so a newly announced split never
requires rewriting history.

Dates NSE has no file for are remembered in missing.json, so a backfill never asks for
the same holiday twice.
"""
from __future__ import annotations

import datetime as dt
import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pandas as pd

from .calendar import TradingCalendar
from .corporate_actions import CorporateActionStore, apply_adjustments
from .nse import NSEClient, NSEError

# EQ is the normal segment. BE/BZ are trade-for-trade segments that stocks move into
# and back out of; keeping them avoids holes in a stock's history. RR (REITs) and IV
# (InvITs) are included because NSE puts REITs in indices such as the Nifty 500.
SERIES = ("EQ", "BE", "BZ", "RR", "IV")
_SERIES_RANK = {s: i for i, s in enumerate(SERIES)}

OHLCV = {"open": "Open", "high": "High", "low": "Low", "close": "Close", "volume": "Volume"}


def period_start(period: str, end: dt.date) -> dt.date:
    """'2y' / '18mo' / '90d' / 'max' -> first date to load."""
    if period == "max":
        return dt.date(1994, 1, 1)
    m = re.fullmatch(r"(\d+)(y|mo|d)", period.strip().lower())
    if not m:
        raise ValueError(f"bad period '{period}' (use e.g. 2y, 6mo, 90d or max)")
    n, unit = int(m.group(1)), m.group(2)
    days = {"y": 365.25, "mo": 30.44, "d": 1}[unit] * n
    return end - dt.timedelta(days=int(days) + 1)


class BhavStore:
    def __init__(self, cache_dir: Path) -> None:
        self.root = Path(cache_dir) / "nse" / "bhav"
        self._missing_path = self.root / "missing.json"

    # ---- reading -------------------------------------------------------------
    def years(self) -> list[int]:
        if not self.root.exists():
            return []
        return sorted(int(p.stem) for p in self.root.glob("[0-9][0-9][0-9][0-9].parquet"))

    def _read_year(self, year: int, symbols: list[str] | None = None) -> pd.DataFrame:
        path = self.root / f"{year}.parquet"
        if not path.exists():
            return pd.DataFrame()
        filters = [("symbol", "in", list(symbols))] if symbols else None
        return pd.read_parquet(path, filters=filters)

    def dates(self) -> set[dt.date]:
        out: set[dt.date] = set()
        for y in self.years():
            d = pd.read_parquet(self.root / f"{y}.parquet", columns=["date"])["date"]
            out.update(pd.to_datetime(d.unique()).date)
        return out

    def last_date(self) -> dt.date | None:
        ys = self.years()
        if not ys:
            return None
        d = pd.read_parquet(self.root / f"{ys[-1]}.parquet", columns=["date"])["date"]
        return pd.Timestamp(d.max()).date() if len(d) else None

    def read(self, start: dt.date, symbols: list[str] | None = None) -> pd.DataFrame:
        parts = [self._read_year(y, symbols) for y in self.years() if y >= start.year]
        parts = [p for p in parts if not p.empty]
        if not parts:
            return pd.DataFrame()
        df = pd.concat(parts, ignore_index=True)
        return df[df["date"] >= pd.Timestamp(start)]

    def missing(self) -> set[dt.date]:
        if not self._missing_path.exists():
            return set()
        return {dt.date.fromisoformat(s) for s in json.loads(self._missing_path.read_text())}

    # ---- writing -------------------------------------------------------------
    def _save_missing(self, missing: set[dt.date]) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        self._missing_path.write_text(json.dumps(sorted(d.isoformat() for d in missing)))

    def add(self, frames: list[pd.DataFrame]) -> None:
        """Merge parsed bhavcopies into the year files (later rows win on duplicates)."""
        if not frames:
            return
        new = pd.concat(frames, ignore_index=True)
        new = new[new["series"].isin(SERIES)]
        self.root.mkdir(parents=True, exist_ok=True)
        for year, chunk in new.groupby(new["date"].dt.year):
            path = self.root / f"{year}.parquet"
            merged = pd.concat([pd.read_parquet(path), chunk], ignore_index=True) if path.exists() else chunk
            merged = (merged.drop_duplicates(["date", "symbol", "series"], keep="last")
                            .sort_values(["date", "symbol"]).reset_index(drop=True))
            tmp = path.with_suffix(".tmp")
            merged.to_parquet(tmp, index=False)
            tmp.replace(path)

    def update(self, client: NSEClient, calendar: TradingCalendar, start: dt.date, end: dt.date,
               progress: Callable[[int, int, dt.date], None] | None = None,
               flush_every: int = 40) -> dict:
        """Download every missing day in [start, end]. Safe to interrupt and re-run.

        Weekends and holidays are requested too (once; closed days are remembered): NSE
        holds special sessions on them, such as Budget-day Saturdays and Diwali's Muhurat
        trading. The calendar is used only to order known holidays last."""
        have, missing = self.dates(), self.missing()
        every_day = [start + dt.timedelta(days=i) for i in range((end - start).days + 1)]
        todo = [d for d in every_day if d not in have and d not in missing]
        todo.sort(key=lambda d: not calendar.is_trading_day(d))     # likely trading days first
        added: list[pd.DataFrame] = []
        stats: dict[str, Any] = {"requested": len(todo), "added": 0, "no_file": 0, "errors": []}
        for i, day in enumerate(todo, 1):
            if progress:
                progress(i, len(todo), day)
            try:
                df = client.bhavcopy(day)
            except NSEError as e:
                stats["errors"].append(f"{day}: {e}")
                continue
            actual = None if df is None or df.empty else df["date"].iloc[0].date()
            if actual != day:
                # No file, or NSE served another day's file under this date: a closed day.
                # Only remember it once the day is safely in the past (files can be late).
                if day < end or actual is not None:
                    missing.add(day)
                stats["no_file"] += 1
            if actual is not None and actual not in have:
                added.append(df)
                have.add(actual)
                stats["added"] += 1
            if len(added) >= flush_every:
                self.add(added)
                self._save_missing(missing)
                added = []
        self.add(added)
        self._save_missing(missing)
        return stats


def _to_ohlcv(raw: pd.DataFrame) -> pd.DataFrame:
    df = raw.assign(_rank=raw["series"].map(_SERIES_RANK))
    df = df.sort_values(["date", "_rank"]).drop_duplicates("date", keep="first")
    df = df.dropna(subset=["close"])
    out = df.set_index(pd.DatetimeIndex(df["date"], name="Date"))
    cols = {**OHLCV, "deliv_pct": "DelivPct"}
    out = out[list(cols)].rename(columns=cols)
    for c in ("Open", "High", "Low"):                       # rare blanks: fall back to close
        out[c] = out[c].fillna(out["Close"])
    out["Volume"] = out["Volume"].fillna(0)
    return out


def load_history(symbols: list[str], cache_dir: Path, period: str = "2y",
                 end: dt.date | None = None, adjust: bool = True,
                 ) -> tuple[dict[str, pd.DataFrame], list[str]]:
    """Adjusted OHLCV frames from the local store: ({symbol: frame}, [symbols with no data]).

    Frames have Open/High/Low/Close/Volume plus DelivPct (delivery %, unadjusted)."""
    store = BhavStore(cache_dir)
    last = end or store.last_date()
    if last is None:
        return {}, list(symbols)
    raw = store.read(period_start(period, last), symbols)
    events = CorporateActionStore(cache_dir).load() if adjust else pd.DataFrame()
    out: dict[str, pd.DataFrame] = {}
    if raw.empty:
        return out, list(symbols)
    for sym, g in raw.groupby("symbol", sort=False):
        if adjust and not events.empty:
            g = apply_adjustments(g, events[events["symbol"] == sym])
        out[str(sym)] = _to_ohlcv(g)
    return out, [s for s in symbols if s not in out]
