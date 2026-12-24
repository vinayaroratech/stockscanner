"""Split and bonus adjustment from NSE's corporate-action announcements.

NSE's bhavcopy prices are raw, so a 1:5 split looks like an 80% crash. Each split or
bonus becomes a price factor: prices before the ex-date are divided by it and volumes
multiplied by it (backward adjustment, the convention charting platforms use).

  "Face Value Split (Sub-Division) - From Rs 10/- Per Share To Rs 2/- Per Share" -> 5
  "Bonus 1:1"  (1 new share for every 1 held)                                     -> 2
  "Consolidation ... From Rs 1/- To Rs 10/-"                                      -> 0.1

Not adjusted: dividends (small, and price-only scans hardly notice them), rights issues
and demergers (the factor can't be read from the text). The data checks flag big
unexplained gaps so these can be reviewed.
"""
from __future__ import annotations

import datetime as dt
import json
import re
from pathlib import Path

import pandas as pd

from .nse import NSEClient

_FACE = re.compile(r"from\s+(?:rs|re|inr)\.?\s*([\d.]+).*?\bto\s+(?:rs|re|inr)\.?\s*([\d.]+)", re.I | re.S)
_BONUS = re.compile(r"bonus\s+(\d+)\s*:\s*(\d+)", re.I)

PRICE_COLS = ("open", "high", "low", "close", "prev_close")
QTY_COLS = ("volume", "deliv_qty")


def parse_action(subject: str) -> tuple[str, float] | None:
    """(kind, factor) for a split, consolidation or bonus; None for anything else."""
    s = subject.strip()
    low = s.lower()
    if "split" in low or "sub-division" in low or "subdivision" in low or "consolidation" in low:
        m = _FACE.search(s)
        if m:
            old, new = float(m.group(1)), float(m.group(2))
            if old > 0 and new > 0 and old != new:
                return ("split" if old > new else "consolidation", old / new)
        return None
    m = _BONUS.search(s)
    if m:
        a, b = int(m.group(1)), int(m.group(2))
        if a > 0 and b > 0:
            return ("bonus", (a + b) / b)
    return None


def looks_like_adjustment(subject: str) -> bool:
    low = subject.lower()
    return any(k in low for k in ("split", "sub-division", "consolidation", "bonus"))


def parse_actions(records: list[dict]) -> tuple[pd.DataFrame, list[dict]]:
    """Return (events, unparsed). Events: symbol, ex_date, kind, factor, subject."""
    rows, unparsed = [], []
    for r in records:
        subject, ex = str(r.get("subject", "")), str(r.get("exDate", ""))
        if not looks_like_adjustment(subject):
            continue
        parsed = parse_action(subject)
        try:
            ex_date = dt.datetime.strptime(ex, "%d-%b-%Y").date()
        except ValueError:
            parsed = None
        if parsed is None:
            unparsed.append(r)
            continue
        rows.append({"symbol": str(r.get("symbol", "")).strip(), "ex_date": ex_date,
                     "kind": parsed[0], "factor": parsed[1], "subject": subject})
    ev = pd.DataFrame(rows, columns=["symbol", "ex_date", "kind", "factor", "subject"])
    if not ev.empty:
        ev = ev.drop_duplicates(["symbol", "ex_date", "kind", "factor"]).sort_values(["symbol", "ex_date"])
    return ev.reset_index(drop=True), unparsed


def apply_adjustments(df: pd.DataFrame, events: pd.DataFrame) -> pd.DataFrame:
    """Backward-adjust one symbol's raw rows (columns from nse.parse_bhavcopy)."""
    if events.empty or df.empty:
        return df
    out = df.copy()
    for c in (*PRICE_COLS, *QTY_COLS):
        if c in out:
            out[c] = out[c].astype("float64")        # ratios like 1.5 need floats
    dates = pd.to_datetime(out["date"])
    for _, e in events.iterrows():
        ex = pd.Timestamp(e["ex_date"])
        before = dates < ex
        f = float(e["factor"])
        for c in PRICE_COLS:
            if c in out:
                # NSE leaves the ex-day's PREV_CLOSE raw too: it is the pre-ex close.
                rows = (dates <= ex) if c == "prev_close" else before
                out.loc[rows, c] = out.loc[rows, c] / f
        for c in QTY_COLS:
            if c in out:
                out.loc[before, c] = out.loc[before, c] * f
    return out


class CorporateActionStore:
    """Caches parsed split/bonus events under <cache>/nse/."""

    def __init__(self, cache_dir: Path) -> None:
        self.root = Path(cache_dir) / "nse"
        self.path = self.root / "corporate_actions.parquet"
        self.meta = self.root / "corporate_actions.json"

    def load(self) -> pd.DataFrame:
        if not self.path.exists():
            return pd.DataFrame(columns=["symbol", "ex_date", "kind", "factor", "subject"])
        ev = pd.read_parquet(self.path)
        ev["ex_date"] = pd.to_datetime(ev["ex_date"]).dt.date
        return ev

    def _meta(self) -> dict:
        return json.loads(self.meta.read_text()) if self.meta.exists() else {}

    def last_fetch(self) -> dt.date | None:
        m = self._meta()
        return dt.date.fromisoformat(m["fetched_on"]) if "fetched_on" in m else None

    def refresh(self, client: NSEClient, start: dt.date, today: dt.date) -> tuple[int, list[dict]]:
        """Fetch announcements covering `start` to 90 days ahead, skipping what is cached.

        Returns (number of events stored, unparsed split/bonus records)."""
        meta, existing = self._meta(), self.load()
        end = today + dt.timedelta(days=90)          # ex-dates are announced in advance
        if "fetched_on" in meta and "from" in meta:
            covered_from = dt.date.fromisoformat(meta["from"])
            last = dt.date.fromisoformat(meta["fetched_on"])
            ranges = [(last - dt.timedelta(days=30), end)]
            if start < covered_from:
                ranges.append((start, covered_from))
            covered_from = min(start, covered_from)
        else:
            ranges, covered_from = [(start, end)], start
        records: list[dict] = []
        for lo, hi in ranges:
            cur = lo
            while cur <= hi:                         # one request per year keeps responses small
                chunk_end = min(hi, dt.date(cur.year, 12, 31))
                records.extend(client.corporate_actions(cur, chunk_end))
                cur = chunk_end + dt.timedelta(days=1)
        ev, unparsed = parse_actions(records)
        merged = pd.concat([existing, ev], ignore_index=True) if not existing.empty else ev
        if not merged.empty:
            merged = merged.drop_duplicates(["symbol", "ex_date", "kind", "factor"]).sort_values(
                ["symbol", "ex_date"]).reset_index(drop=True)
        self.root.mkdir(parents=True, exist_ok=True)
        merged.to_parquet(self.path, index=False)
        self.meta.write_text(json.dumps({"fetched_on": today.isoformat(), "from": covered_from.isoformat()}))
        return len(merged), unparsed
