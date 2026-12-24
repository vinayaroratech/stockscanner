"""One entry point for daily history, whichever source is configured.

- ``nse`` (default): NSE's official bhavcopies, stored locally and adjusted for splits
  and bonuses. The store is brought up to date automatically; the first run backfills
  the requested period (about a second per trading day).
- ``yahoo``: Yahoo Finance via yfinance. Quick to start, but unofficial and sometimes
  late or wrong for NSE symbols.

If NSE can't be reached and nothing is stored yet, `get_history` falls back to Yahoo.
"""
from __future__ import annotations

import datetime as dt
from collections.abc import Callable
from pathlib import Path

import pandas as pd

from .calendar import load_calendar, today_ist
from .corporate_actions import CorporateActionStore
from .nse import NSEClient, NSEError
from .provider import fetch_history
from .store import BhavStore, load_history, period_start

SOURCES = ("nse", "yahoo")

Progress = Callable[[int, int, dt.date], None]
Log = Callable[[str], None]


def update_nse(cache_dir: Path, period: str, client: NSEClient | None = None,
               progress: Progress | None = None, refresh_actions: bool = False,
               now: dt.datetime | None = None) -> dict:
    """Bring the local NSE store up to date and covering `period`."""
    client = client or NSEClient()
    cal = load_calendar(cache_dir, client, today=today_ist(now))
    end = cal.last_completed_session(now)
    start = period_start(period, end)
    stats = BhavStore(cache_dir).update(client, cal, start, end, progress=progress)
    actions = CorporateActionStore(cache_dir)
    stats["actions_error"] = None
    if refresh_actions or actions.last_fetch() != today_ist(now) or stats["added"]:
        try:
            n, unparsed = actions.refresh(client, start, today_ist(now))
            stats["actions"], stats["unparsed_actions"] = n, unparsed
        except (NSEError, ValueError, OSError) as e:    # never let a bad API reply stop the update
            stats["actions_error"] = str(e)
    stats["action_events"] = len(actions.load())
    stats["end"] = end
    return stats


def get_history(symbols: list[str], cache_dir: Path, period: str = "2y", source: str = "nse",
                refresh: bool = False, update: bool = True, progress: Progress | None = None,
                log: Log = print) -> tuple[dict[str, pd.DataFrame], list[str]]:
    """({symbol: adjusted OHLCV frame}, [symbols with no data])."""
    if source not in SOURCES:
        raise ValueError(f"unknown data source '{source}' (use {' or '.join(SOURCES)})")
    if source == "yahoo":
        return fetch_history(symbols, cache_dir, period=period, refresh=refresh)

    if update:
        try:
            stats = update_nse(cache_dir, period, progress=progress, refresh_actions=refresh)
        except (NSEError, OSError) as e:
            stats = {"errors": [str(e)], "actions_error": None}
        if stats["errors"]:
            log(f"NSE download problems on {len(stats['errors'])} day(s), e.g. {stats['errors'][0]}")
        if stats.get("actions_error"):
            log(f"Corporate actions not refreshed ({stats['actions_error']}); using the cached list.")
    if BhavStore(cache_dir).last_date() is None:
        log("No NSE data available; falling back to Yahoo Finance.")
        return fetch_history(symbols, cache_dir, period=period, refresh=refresh)
    return load_history(symbols, cache_dir, period=period)
