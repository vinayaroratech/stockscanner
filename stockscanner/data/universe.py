"""Symbol universes for NSE.

Index constituents come from NSE's public index files (nifty50, nifty500, midcap150, ...)
and are cached locally. A copy of the Nifty 50 is bundled as an offline fallback.
"""
from __future__ import annotations

import time
from pathlib import Path

from .nse import INDEX_FILES, NSEClient, NSEError

NIFTY50 = [
    "RELIANCE", "TCS", "HDFCBANK", "ICICIBANK", "INFY", "HINDUNILVR", "ITC", "SBIN",
    "BHARTIARTL", "KOTAKBANK", "LT", "AXISBANK", "ASIANPAINT", "MARUTI", "BAJFINANCE",
    "HCLTECH", "SUNPHARMA", "TITAN", "ULTRACEMCO", "WIPRO", "NESTLEIND", "ONGC", "NTPC",
    "POWERGRID", "M&M", "TATASTEEL", "JSWSTEEL", "ADANIENT", "ADANIPORTS", "COALINDIA",
    "BAJAJFINSV", "TECHM", "INDUSINDBK", "HINDALCO", "GRASIM", "CIPLA", "DRREDDY",
    "EICHERMOT", "BRITANNIA", "APOLLOHOSP", "DIVISLAB", "HEROMOTOCO", "BPCL", "SBILIFE",
    "HDFCLIFE", "TATACONSUM", "BAJAJ-AUTO", "SHRIRAMFIN", "TRENT", "BEL",
]

MAX_AGE_DAYS = 7         # index lists change at most twice a year; refresh weekly


def to_yahoo(symbol: str) -> str:
    """NSE symbol -> Yahoo ticker (RELIANCE -> RELIANCE.NS)."""
    s = symbol.strip().upper()
    return s if s.endswith(".NS") else f"{s}.NS"


def universe_names() -> list[str]:
    return ["all", *INDEX_FILES]


def load_universe(name: str, cache_dir: Path, client: NSEClient | None = None) -> list[str]:
    """Symbols of an NSE index (or `all` listed EQ stocks), cached for a week.

    `nifty50` falls back to the bundled list when NSE can't be reached."""
    name = name.lower()
    if name not in universe_names():
        raise ValueError(f"Unknown universe '{name}' (use one of: {', '.join(universe_names())}, "
                         "or --symbols)")
    cache = Path(cache_dir) / "universe" / f"{name}.txt"
    if cache.exists() and time.time() - cache.stat().st_mtime < MAX_AGE_DAYS * 86400:
        return cache.read_text(encoding="utf-8").split()
    try:
        symbols = (client or NSEClient()).index_constituents(name)
    except (NSEError, KeyError, ValueError) as e:
        if cache.exists():                       # stale beats nothing
            return cache.read_text(encoding="utf-8").split()
        if name == "nifty50":
            return list(NIFTY50)
        raise RuntimeError(f"could not download the {name} list from NSE: {e}") from e
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text("\n".join(symbols), encoding="utf-8")
    return symbols
