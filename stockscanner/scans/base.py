"""A scan is a function (df, **params) -> dict | None.

Return None if the stock does not match, otherwise a dict of the values behind
the match (shown in the output). `df` is daily OHLCV, oldest first; the last
row is the most recent completed bar.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import pandas as pd

MIN_BARS = 60


@dataclass
class Scan:
    name: str
    description: str
    fn: Callable[..., dict | None]

    @property
    def category(self) -> str:
        """The module the scan lives in: breakout, candles, momentum, patterns, trend or volume."""
        return self.fn.__module__.rsplit(".", 1)[-1]

    def run(self, df: pd.DataFrame, **params) -> dict | None:
        if len(df) < MIN_BARS:
            return None
        return self.fn(df, **params)


REGISTRY: dict[str, Scan] = {}


def scan(name: str, description: str):
    def deco(fn):
        REGISTRY[name] = Scan(name, description, fn)
        return fn
    return deco


def get_scans(names: list[str]) -> list[Scan]:
    missing = [n for n in names if n not in REGISTRY]
    if missing:
        raise KeyError(f"Unknown scan(s): {', '.join(missing)}. Available: {', '.join(sorted(REGISTRY))}")
    return [REGISTRY[n] for n in names]
