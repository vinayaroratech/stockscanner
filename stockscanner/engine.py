"""Run scans over a universe of OHLC frames."""
from __future__ import annotations

import pandas as pd

from .scans import get_scans


def run_scans(data: dict[str, pd.DataFrame], scan_names: list[str], mode: str = "any",
              params: dict[str, dict] | None = None) -> pd.DataFrame:
    """mode='any': a row per (symbol, scan) hit. mode='all': only symbols matching every scan
    (a pipe, like PKScreener's chained scans), with the hits merged into one row."""
    scans = get_scans(scan_names)
    params = params or {}
    rows: list[dict] = []
    for symbol, df in data.items():
        hits = {}
        for s in scans:
            try:
                res = s.run(df, **params.get(s.name, {}))
            except Exception:
                res = None
            if res is not None:
                hits[s.name] = res
        if mode == "all":
            if len(hits) == len(scans):
                merged: dict = {}
                for r in hits.values():
                    merged.update(r)
                rows.append({"symbol": symbol, "scans": "+".join(hits), **merged})
        else:
            for name, r in hits.items():
                rows.append({"symbol": symbol, "scans": name, **r})
    return pd.DataFrame(rows)
