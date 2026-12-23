"""Symbol universes for NSE.

`nifty50` is bundled (fast, offline). `nifty500` is fetched from NSE's public
index file and cached locally; if the fetch fails you get a clear error and can
fall back to `--symbols` or `nifty50`.
"""
from __future__ import annotations

import io
from pathlib import Path

import pandas as pd
import requests

NIFTY50 = [
    "RELIANCE", "TCS", "HDFCBANK", "ICICIBANK", "INFY", "HINDUNILVR", "ITC", "SBIN",
    "BHARTIARTL", "KOTAKBANK", "LT", "AXISBANK", "ASIANPAINT", "MARUTI", "BAJFINANCE",
    "HCLTECH", "SUNPHARMA", "TITAN", "ULTRACEMCO", "WIPRO", "NESTLEIND", "ONGC", "NTPC",
    "POWERGRID", "M&M", "TATASTEEL", "JSWSTEEL", "ADANIENT", "ADANIPORTS", "COALINDIA",
    "BAJAJFINSV", "TECHM", "INDUSINDBK", "HINDALCO", "GRASIM", "CIPLA", "DRREDDY",
    "EICHERMOT", "BRITANNIA", "APOLLOHOSP", "DIVISLAB", "HEROMOTOCO", "BPCL", "SBILIFE",
    "HDFCLIFE", "TATACONSUM", "BAJAJ-AUTO", "SHRIRAMFIN", "TRENT", "BEL",
]

NIFTY500_URL = "https://archives.nseindia.com/content/indices/ind_nifty500list.csv"


def to_yahoo(symbol: str) -> str:
    """NSE symbol -> Yahoo ticker (RELIANCE -> RELIANCE.NS)."""
    s = symbol.strip().upper()
    return s if s.endswith(".NS") else f"{s}.NS"


def _nifty500(cache_dir: Path) -> list[str]:
    cache = cache_dir / "nifty500.csv"
    if cache.exists():
        df = pd.read_csv(cache)
    else:
        r = requests.get(NIFTY500_URL, headers={"User-Agent": "Mozilla/5.0"}, timeout=20)
        r.raise_for_status()
        cache_dir.mkdir(parents=True, exist_ok=True)
        cache.write_text(r.text, encoding="utf-8")
        df = pd.read_csv(io.StringIO(r.text))
    return df["Symbol"].dropna().astype(str).tolist()


def load_universe(name: str, cache_dir: Path) -> list[str]:
    name = name.lower()
    if name == "nifty50":
        return list(NIFTY50)
    if name == "nifty500":
        return _nifty500(cache_dir)
    raise ValueError(f"Unknown universe '{name}' (use nifty50, nifty500, or --symbols)")
