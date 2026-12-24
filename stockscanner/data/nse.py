"""Client for NSE's public archive files and website API.

Files used:
- Full bhavcopy (one CSV per trading day, with delivery data):
  https://nsearchives.nseindia.com/products/content/sec_bhavdata_full_DDMMYYYY.csv
- Corporate actions and the holiday list from www.nseindia.com/api, which needs a
  browser-like session (cookies from the home page first).

Two quirks of the bhavcopy are handled by the callers:
- Prices are raw (NOT adjusted for splits or bonuses), and PREV_CLOSE is raw too.
- On some non-trading days NSE serves the previous trading day's file under the new
  URL, so the date inside the file (DATE1) is the truth, not the requested date.

Be polite: requests are sequential with a small delay. Don't hammer NSE's servers.
"""
from __future__ import annotations

import contextlib
import datetime as dt
import io
import time
from typing import Any

import pandas as pd
import requests

ARCHIVE = "https://nsearchives.nseindia.com"
SITE = "https://www.nseindia.com"
USER_AGENT = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")

BHAV_COLUMNS = {
    "SYMBOL": "symbol", "SERIES": "series", "DATE1": "date", "PREV_CLOSE": "prev_close",
    "OPEN_PRICE": "open", "HIGH_PRICE": "high", "LOW_PRICE": "low", "CLOSE_PRICE": "close",
    "TTL_TRD_QNTY": "volume", "TURNOVER_LACS": "turnover_lacs", "NO_OF_TRADES": "trades",
    "DELIV_QTY": "deliv_qty", "DELIV_PER": "deliv_pct",
}

# NSE's archive file for each index's current constituents.
INDEX_FILES = {
    "nifty50": "ind_nifty50list.csv",
    "niftynext50": "ind_niftynext50list.csv",
    "nifty100": "ind_nifty100list.csv",
    "nifty200": "ind_nifty200list.csv",
    "nifty500": "ind_nifty500list.csv",
    "midcap50": "ind_niftymidcap50list.csv",
    "midcap100": "ind_niftymidcap100list.csv",
    "midcap150": "ind_niftymidcap150list.csv",
    "smallcap50": "ind_niftysmallcap50list.csv",
    "smallcap100": "ind_niftysmallcap100list.csv",
    "smallcap250": "ind_niftysmallcap250list.csv",
}


class NSEError(RuntimeError):
    """A request failed for a reason other than 'file does not exist'."""


def parse_bhavcopy(text: str) -> pd.DataFrame:
    """Parse a sec_bhavdata_full CSV into tidy columns (raw prices)."""
    df = pd.read_csv(io.StringIO(text), skipinitialspace=True, dtype=str)
    df.columns = [c.strip() for c in df.columns]
    missing = [c for c in BHAV_COLUMNS if c not in df.columns]
    if missing:
        raise NSEError(f"unexpected bhavcopy format, missing columns {missing}")
    df = df[list(BHAV_COLUMNS)].rename(columns=BHAV_COLUMNS)
    for c in ("symbol", "series"):
        df[c] = df[c].str.strip()
    df["date"] = pd.to_datetime(df["date"].str.strip(), format="%d-%b-%Y")
    num = [c for c in df.columns if c not in ("symbol", "series", "date")]
    for c in num:
        df[c] = pd.to_numeric(df[c].str.strip().replace("-", None), errors="coerce").astype("float64")
    return df


class NSEClient:
    def __init__(self, delay: float = 0.35, retries: int = 3, timeout: float = 25,
                 session: requests.Session | None = None) -> None:
        self.delay, self.retries, self.timeout = delay, retries, timeout
        self.session = session or requests.Session()
        self.session.headers.update({"User-Agent": USER_AGENT, "Accept": "*/*",
                                     "Accept-Language": "en-US,en;q=0.9"})
        self._warmed = False
        self._last = 0.0

    def _get(self, url: str, api: bool = False) -> requests.Response | None:
        """GET with retries. Returns None for 404 (no such file); raises NSEError otherwise."""
        if api and not self._warmed:
            with contextlib.suppress(requests.RequestException):
                self.session.get(SITE, timeout=self.timeout)
            self._warmed = True
        headers = {"Referer": SITE + "/", "Accept": "application/json, text/plain, */*"} if api else None
        last_err = ""
        for attempt in range(self.retries):
            wait = self.delay - (time.monotonic() - self._last)
            if wait > 0:
                time.sleep(wait)
            try:
                r = self.session.get(url, timeout=self.timeout, headers=headers)
                self._last = time.monotonic()
            except requests.RequestException as e:
                last_err = f"{type(e).__name__}: {e}"
            else:
                if r.status_code == 200:
                    return r
                if r.status_code == 404:
                    return None
                last_err = f"HTTP {r.status_code}"
                if api and r.status_code in (401, 403):
                    self._warmed = False        # refresh cookies and try again
            time.sleep(1.5 * (attempt + 1))
        raise NSEError(f"{url}: {last_err}")

    def _get_json(self, url: str) -> Any:
        """GET an API URL and decode JSON. NSE sometimes answers with an HTML or empty page
        (bot protection, expired cookies); that is retried with fresh cookies, then raised
        as NSEError with the start of the reply so the cause shows in logs."""
        last_err = ""
        for _ in range(self.retries):
            r = self._get(url, api=True)
            if r is None:
                return None
            try:
                return r.json()
            except ValueError:
                snippet = " ".join(r.text[:120].split())
                last_err = (f"expected JSON, got {r.headers.get('Content-Type', 'no content type')} "
                            f"({len(r.text)} bytes): {snippet!r}")
                self._warmed = False
                time.sleep(2)
        raise NSEError(f"{url}: {last_err}")

    def bhavcopy(self, day: dt.date) -> pd.DataFrame | None:
        """Full bhavcopy for a day, or None if NSE has no file for that date."""
        r = self._get(f"{ARCHIVE}/products/content/sec_bhavdata_full_{day:%d%m%Y}.csv")
        if r is None or not r.text.strip():
            return None
        return parse_bhavcopy(r.text)

    def corporate_actions(self, start: dt.date, end: dt.date) -> list[dict]:
        url = (f"{SITE}/api/corporates-corporateActions?index=equities"
               f"&from_date={start:%d-%m-%Y}&to_date={end:%d-%m-%Y}")
        data = self._get_json(url)
        return list(data) if data is not None else []

    def holidays(self) -> list[dt.date]:
        """This year's trading holidays for the cash market (CM)."""
        data = self._get_json(f"{SITE}/api/holiday-master?type=trading")
        if data is None:
            return []
        return [dt.datetime.strptime(h["tradingDate"], "%d-%b-%Y").date() for h in data.get("CM", [])]

    def index_constituents(self, name: str) -> list[str]:
        if name == "all":
            r = self._get(f"{ARCHIVE}/content/equities/EQUITY_L.csv")
            if r is None:
                raise NSEError("EQUITY_L.csv not found")
            df = pd.read_csv(io.StringIO(r.text), skipinitialspace=True, dtype=str)
            df.columns = [c.strip() for c in df.columns]
            return df.loc[df["SERIES"].str.strip() == "EQ", "SYMBOL"].str.strip().tolist()
        if name not in INDEX_FILES:
            raise ValueError(f"unknown index '{name}'. Known: all, {', '.join(INDEX_FILES)}")
        r = self._get(f"{ARCHIVE}/content/indices/{INDEX_FILES[name]}")
        if r is None:
            raise NSEError(f"{INDEX_FILES[name]} not found")
        df = pd.read_csv(io.StringIO(r.text), skipinitialspace=True, dtype=str)
        return df["Symbol"].str.strip().tolist()
