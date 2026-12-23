"""Daily OHLCV download (yfinance) with a per-symbol parquet cache.

A cached file is reused if it was written today; otherwise the symbol is
re-downloaded. Symbols that fail or return no data are reported, not fatal.
"""
from __future__ import annotations

import datetime as dt
from pathlib import Path

import pandas as pd

from .universe import to_yahoo

FIELDS = ["Open", "High", "Low", "Close", "Volume"]


def _cache_path(cache_dir: Path, symbol: str, period: str = "2y") -> Path:
    safe = symbol.replace("&", "_AND_").replace("-", "_")
    return cache_dir / "ohlc" / f"{safe}_{period}.parquet"


def _is_fresh(path: Path) -> bool:
    if not path.exists():
        return False
    return dt.date.fromtimestamp(path.stat().st_mtime) == dt.date.today()


def _clean(df: pd.DataFrame) -> pd.DataFrame:
    df = df[FIELDS].dropna(subset=["Close"]).copy()
    df.index = pd.to_datetime(df.index).tz_localize(None)
    return df[~df.index.duplicated(keep="last")].sort_index()


def fetch_history(symbols: list[str], cache_dir: Path, period: str = "2y",
                  refresh: bool = False) -> tuple[dict[str, pd.DataFrame], list[str]]:
    """Return ({symbol: OHLCV frame}, [failed symbols])."""
    import yfinance as yf

    out: dict[str, pd.DataFrame] = {}
    todo: list[str] = []
    for s in symbols:
        p = _cache_path(cache_dir, s, period)
        if not refresh and _is_fresh(p):
            out[s] = pd.read_parquet(p)
        else:
            todo.append(s)

    failed: list[str] = []
    # download in chunks so one bad batch doesn't sink everything
    for i in range(0, len(todo), 50):
        chunk = todo[i:i + 50]
        tickers = [to_yahoo(s) for s in chunk]
        try:
            raw = yf.download(tickers, period=period, interval="1d", group_by="ticker",
                              auto_adjust=True, threads=True, progress=False)
        except Exception:
            failed.extend(chunk)
            continue
        for s, t in zip(chunk, tickers, strict=True):
            try:
                sub = raw[t] if isinstance(raw.columns, pd.MultiIndex) else raw
                df = _clean(sub)
            except Exception:
                df = pd.DataFrame()
            if df.empty:
                failed.append(s)
                continue
            p = _cache_path(cache_dir, s, period)
            p.parent.mkdir(parents=True, exist_ok=True)
            df.to_parquet(p)
            out[s] = df
    return out, failed
