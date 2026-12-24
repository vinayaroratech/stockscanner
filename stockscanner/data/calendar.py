"""NSE trading calendar.

Holidays come from NSE's holiday API (current year only) and are cached. The API is
sometimes blocked, so the calendar degrades gracefully: without holidays it treats every
weekday as a trading day, and the bhavcopy downloader treats "no file" as a closed day.
"""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from zoneinfo import ZoneInfo

from .nse import NSEClient, NSEError

IST = ZoneInfo("Asia/Kolkata")
MARKET_CLOSE = dt.time(15, 30)


def today_ist(now: dt.datetime | None = None) -> dt.date:
    return (now or dt.datetime.now(IST)).astimezone(IST).date()


class TradingCalendar:
    def __init__(self, holidays: set[dt.date] | None = None) -> None:
        self.holidays = set(holidays or ())

    def is_trading_day(self, d: dt.date) -> bool:
        return d.weekday() < 5 and d not in self.holidays

    def trading_days(self, start: dt.date, end: dt.date) -> list[dt.date]:
        days, d = [], start
        while d <= end:
            if self.is_trading_day(d):
                days.append(d)
            d += dt.timedelta(days=1)
        return days

    def last_completed_session(self, now: dt.datetime | None = None) -> dt.date:
        """Most recent trading day whose session has closed."""
        now = (now or dt.datetime.now(IST)).astimezone(IST)
        d = now.date()
        if not (self.is_trading_day(d) and now.time() >= MARKET_CLOSE):
            d -= dt.timedelta(days=1)
            while not self.is_trading_day(d):
                d -= dt.timedelta(days=1)
        return d


def load_calendar(cache_dir: Path, client: NSEClient | None = None,
                  max_age_days: int = 7, today: dt.date | None = None) -> TradingCalendar:
    """Calendar with cached holidays, refreshed from NSE when older than `max_age_days`."""
    path = Path(cache_dir) / "nse" / "holidays.json"
    today = today or today_ist()
    cached: dict = json.loads(path.read_text()) if path.exists() else {}
    fetched = dt.date.fromisoformat(cached["fetched_on"]) if "fetched_on" in cached else None
    if client is not None and (fetched is None or (today - fetched).days >= max_age_days):
        try:
            fresh = client.holidays()
        except NSEError:
            fresh = []
        if fresh:
            years = cached.get("years", {})
            for d in fresh:
                years.setdefault(str(d.year), [])
            for y in {str(d.year) for d in fresh}:
                years[y] = sorted({d.isoformat() for d in fresh if str(d.year) == y})
            cached = {"fetched_on": today.isoformat(), "years": years}
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(cached, indent=1))
    days = {dt.date.fromisoformat(s) for ys in cached.get("years", {}).values() for s in ys}
    return TradingCalendar(days)
