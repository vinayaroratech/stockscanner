from __future__ import annotations

import pandas as pd

from ..indicators import atr, rsi, sma
from .base import scan


@scan("breakout52w", "Close above the prior 52-week (252-bar) high")
def breakout_52w(df: pd.DataFrame, lookback: int = 252) -> dict | None:
    prior_high = df["High"].iloc[-lookback - 1:-1].max()
    close = df["Close"].iloc[-1]
    if close > prior_high:
        return {"close": round(close, 2), "prior_high": round(prior_high, 2),
                "pct_above": round((close / prior_high - 1) * 100, 2)}
    return None


@scan("approaching52w", "Within N% below the prior 52-week high (about to break out)")
def approaching_52w(df: pd.DataFrame, lookback: int = 252, within_pct: float = 5.0) -> dict | None:
    prior_high = df["High"].iloc[-lookback - 1:-1].max()
    close = df["Close"].iloc[-1]
    if close <= prior_high and close >= prior_high * (1 - within_pct / 100):
        return {"close": round(close, 2), "prior_high": round(prior_high, 2),
                "pct_below": round((1 - close / prior_high) * 100, 2)}
    return None


@scan("low52w_break", "Today's low is the lowest of the last 250 bars (52-week low breakdown)")
def low_52w_break(df: pd.DataFrame, lookback: int = 250) -> dict | None:
    window = df["Low"].iloc[-lookback:]
    if len(window) >= 120 and df["Low"].iloc[-1] <= window.min():
        return {"close": round(df["Close"].iloc[-1], 2), "low": round(df["Low"].iloc[-1], 2)}
    return None


@scan("high10_break", "Breaks the prior 10-day high on volume with a bullish candle")
def high10_break(df: pd.DataFrame, days: int = 10, vol_mult: float = 1.2) -> dict | None:
    # Mirror image of PKScreener's 10-day-low breakdown rules.
    t = df.iloc[-1]
    prior_high = df["High"].iloc[-days - 1:-1].max()
    vol5 = df["Volume"].iloc[-6:-1].mean()
    r = rsi(df["Close"]).iloc[-1]
    if t["High"] > prior_high and t["Volume"] > vol_mult * vol5 and t["Close"] > t["Open"] and r < 70:
        return {"close": round(t["Close"], 2), "prior_high": round(prior_high, 2),
                "vol_ratio": round(t["Volume"] / vol5, 2), "rsi": round(r, 1)}
    return None


@scan("low10_break", "Breaks the prior 10-day low on volume with a bearish candle (breakdown)")
def low10_break(df: pd.DataFrame, days: int = 10, vol_mult: float = 1.2) -> dict | None:
    t = df.iloc[-1]
    prior_low = df["Low"].iloc[-days - 1:-1].min()
    vol5 = df["Volume"].iloc[-6:-1].mean()
    r = rsi(df["Close"]).iloc[-1]
    if t["Low"] < prior_low and t["Volume"] > vol_mult * vol5 and t["Close"] < t["Open"] and r > 30:
        return {"close": round(t["Close"], 2), "prior_low": round(prior_low, 2),
                "vol_ratio": round(t["Volume"] / vol5, 2), "rsi": round(r, 1)}
    return None


@scan("breaking_out_now", "Today's candle body is >= 3x the average body of the previous 10 candles")
def breaking_out_now(df: pd.DataFrame, mult: float = 3.0) -> dict | None:
    body = (df["Close"] - df["Open"]).abs()
    today, avg = body.iloc[-1], body.iloc[-11:-1].mean()
    if today > 0 and avg > 0 and today >= mult * avg:
        return {"close": round(df["Close"].iloc[-1], 2), "body_x_avg": round(today / avg, 1),
                "bullish": bool(df["Close"].iloc[-1] > df["Open"].iloc[-1])}
    return None


@scan("atr_cross", "Candle body >= ATR(14), RSI >= 55, volume above its recent average")
def atr_cross(df: pd.DataFrame, rsi_min: float = 55.0) -> dict | None:
    body = abs(df["Close"].iloc[-1] - df["Open"].iloc[-1])
    a = atr(df, 14).iloc[-1]
    r = rsi(df["Close"]).iloc[-1]
    vol7 = df["Volume"].iloc[-8:-1].mean()
    if body >= a and r >= rsi_min and df["Volume"].iloc[-1] > vol7:
        return {"close": round(df["Close"].iloc[-1], 2), "atr": round(a, 2), "rsi": round(r, 1)}
    return None


@scan("consolidation", "Tight 20-bar range with ATR contraction (base building)")
def consolidation(df: pd.DataFrame, window: int = 20, max_range_pct: float = 5.0) -> dict | None:
    recent = df.iloc[-window:]
    close = df["Close"].iloc[-1]
    range_pct = (recent["High"].max() - recent["Low"].min()) / close * 100
    a = atr(df, 14)
    # ATR now must be well below its 60-bar average, so it is a real squeeze
    contracting = a.iloc[-1] < 0.8 * a.iloc[-60:].mean()
    near_top = close >= recent["High"].max() * 0.98  # pressing on resistance
    if range_pct <= max_range_pct and contracting and near_top:
        return {"close": round(close, 2), "range_pct": round(range_pct, 2),
                "resistance": round(recent["High"].max(), 2)}
    return None


@scan("nr4_trend", "Narrowest range of 5 bars, in an uptrend (SMA10 > SMA50 > SMA200)")
def nr4_trend(df: pd.DataFrame, min_volume: float = 50_000) -> dict | None:
    if len(df) < 200 or df["Volume"].iloc[-1] <= min_volume:
        return None
    rng = (df["High"] - df["Low"]).iloc[-5:]
    c = df["Close"]
    s10, s50, s200 = sma(c, 10).iloc[-1], sma(c, 50).iloc[-1], sma(c, 200).iloc[-1]
    if rng.iloc[-1] < rng.iloc[:-1].min() and s10 > s50 > s200:
        return {"close": round(c.iloc[-1], 2), "range": round(rng.iloc[-1], 2)}
    return None
