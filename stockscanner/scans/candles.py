"""Candlestick patterns, written from their textbook definitions (TA-Lib is not used).

PKScreener calls TA-Lib for these; TA-Lib's exact thresholds differ, so results will
not match one-for-one.
"""
from __future__ import annotations

import pandas as pd

from .base import scan


def _parts(r):
    """(body, range, lower wick, upper wick) of one candle."""
    o, h, l, c = r["Open"], r["High"], r["Low"], r["Close"]
    return abs(c - o), h - l, min(o, c) - l, h - max(o, c)


def _decline(df, n=5):
    return df["Close"].iloc[-2] < df["Close"].iloc[-2 - n]


def _advance(df, n=5):
    return df["Close"].iloc[-2] > df["Close"].iloc[-2 - n]


@scan("hammer", "Hammer after a decline: long lower wick, small body near the high")
def hammer(df: pd.DataFrame) -> dict | None:
    body, rng, lower, upper = _parts(df.iloc[-1])
    if rng > 0 and body > 0 and lower >= 2 * body and upper <= 0.5 * body and _decline(df):
        return {"close": round(df["Close"].iloc[-1], 2)}
    return None


@scan("shooting_star", "Shooting star after an advance: long upper wick, small body near the low")
def shooting_star(df: pd.DataFrame) -> dict | None:
    body, rng, lower, upper = _parts(df.iloc[-1])
    if rng > 0 and body > 0 and upper >= 2 * body and lower <= 0.5 * body and _advance(df):
        return {"close": round(df["Close"].iloc[-1], 2)}
    return None


@scan("bullish_engulfing", "Green candle engulfing the previous red candle")
def bullish_engulfing(df: pd.DataFrame) -> dict | None:
    t, y = df.iloc[-1], df.iloc[-2]
    if (y["Close"] < y["Open"] and t["Close"] > t["Open"] and t["Open"] <= y["Close"]
            and t["Close"] >= y["Open"] and abs(t["Close"] - t["Open"]) > abs(y["Close"] - y["Open"])):
        return {"close": round(t["Close"], 2)}
    return None


@scan("bearish_engulfing", "Red candle engulfing the previous green candle")
def bearish_engulfing(df: pd.DataFrame) -> dict | None:
    t, y = df.iloc[-1], df.iloc[-2]
    if (y["Close"] > y["Open"] and t["Close"] < t["Open"] and t["Open"] >= y["Close"]
            and t["Close"] <= y["Open"] and abs(t["Close"] - t["Open"]) > abs(y["Close"] - y["Open"])):
        return {"close": round(t["Close"], 2)}
    return None


def _star(df, bullish: bool) -> bool:
    a, b, c = df.iloc[-3], df.iloc[-2], df.iloc[-1]
    avg_body = (df["Close"] - df["Open"]).abs().iloc[-13:-3].mean()
    body_a, body_b = abs(a["Close"] - a["Open"]), abs(b["Close"] - b["Open"])
    if body_a < avg_body or body_b > 0.3 * body_a:
        return False
    mid = (a["Open"] + a["Close"]) / 2
    if bullish:
        return (a["Close"] < a["Open"] and max(b["Open"], b["Close"]) < a["Close"]
                and c["Close"] > c["Open"] and c["Close"] > mid)
    return (a["Close"] > a["Open"] and min(b["Open"], b["Close"]) > a["Close"]
            and c["Close"] < c["Open"] and c["Close"] < mid)


@scan("morning_star", "Long red candle, small gapped-down star, green close above the first's midpoint")
def morning_star(df: pd.DataFrame) -> dict | None:
    return {"close": round(df["Close"].iloc[-1], 2)} if _star(df, True) else None


@scan("evening_star", "Long green candle, small gapped-up star, red close below the first's midpoint")
def evening_star(df: pd.DataFrame) -> dict | None:
    return {"close": round(df["Close"].iloc[-1], 2)} if _star(df, False) else None
