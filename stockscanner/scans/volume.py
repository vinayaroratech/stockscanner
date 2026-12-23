from __future__ import annotations

import pandas as pd

from ..indicators import sma
from .base import scan


@scan("volume_spike", "Up-day with volume >= N x the prior 20-day average")
def volume_spike(df: pd.DataFrame, ratio: float = 2.0) -> dict | None:
    avg = df["Volume"].iloc[-21:-1].mean()
    if not avg or avg <= 0:
        return None
    r = df["Volume"].iloc[-1] / avg
    up = df["Close"].iloc[-1] > df["Close"].iloc[-2]
    if r >= ratio and up:
        chg = (df["Close"].iloc[-1] / df["Close"].iloc[-2] - 1) * 100
        return {"close": round(df["Close"].iloc[-1], 2), "vol_ratio": round(r, 2),
                "chg_pct": round(chg, 2)}
    return None


@scan("lowest_volume", "Volume is the lowest of the last N days (quiet before a possible move)")
def lowest_volume(df: pd.DataFrame, days: int = 30) -> dict | None:
    window = df["Volume"].iloc[-days:]
    if len(window) == days and window.iloc[-1] > 0 and window.iloc[-1] <= window.min():
        return {"close": round(df["Close"].iloc[-1], 2), "volume": int(window.iloc[-1]),
                "days": days}
    return None


@scan("vsa", "Volume spread analysis: 'supply drought' or 'demand rise' after a red candle")
def vsa(df: pd.DataFrame, vol_ma: int = 20) -> dict | None:
    t, y = df.iloc[-1], df.iloc[-2]
    if y["Open"] < y["Close"]:  # previous candle must be red
        return None
    spread0, spread1 = abs(t["Open"] - t["Close"]), abs(y["Open"] - y["Close"])
    lower_wick = max(t["Open"], t["Close"]) - t["Low"]
    vma = sma(df["Volume"], vol_ma).iloc[-1]
    if (spread0 > spread1 and t["Volume"] < y["Volume"] and t["Volume"] < vma
            and t["Close"] <= y["Open"] and spread0 < lower_wick
            and t["Volume"] <= int(y["Volume"] * 0.75)):
        return {"close": round(t["Close"], 2), "signal": "supply_drought"}
    if (spread0 < spread1 and t["Volume"] > y["Volume"] and t["Volume"] > vma
            and t["Close"] <= y["Open"]):
        return {"close": round(t["Close"], 2), "signal": "demand_rise"}
    return None
