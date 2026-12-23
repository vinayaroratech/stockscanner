from __future__ import annotations

import numpy as np
import pandas as pd

from ..indicators import aroon, ema, rsi, sma, supertrend
from .base import scan


@scan("aroon_bullish", "Aroon(14) up line crosses above the down line within the last N bars")
def aroon_bullish(df: pd.DataFrame, period: int = 14, within: int = 3) -> dict | None:
    # PKScreener tests only up > down (a state); a real crossover is stricter.
    up, down = aroon(df, period)
    diff = (up - down)
    crossed = ((diff.shift() <= 0) & (diff > 0)).iloc[-within:].any()
    if diff.iloc[-1] > 0 and crossed:
        return {"close": round(df["Close"].iloc[-1], 2), "aroon_up": round(up.iloc[-1], 0),
                "aroon_down": round(down.iloc[-1], 0)}
    return None


@scan("higher_highs", "4 bars of higher highs, lows and closes, above SuperTrend(7,3) and EMA9")
def higher_highs(df: pd.DataFrame) -> dict | None:
    last4 = df.iloc[-4:]
    h, l, c = last4["High"].to_numpy(), last4["Low"].to_numpy(), last4["Close"].to_numpy()
    if not (np.all(np.diff(h) > 0) and np.all(np.diff(l) > 0) and np.all(np.diff(c) > 0)):
        return None
    st, e9 = supertrend(df, 7, 3.0).iloc[-1], ema(df["Close"], 9).iloc[-1]
    if c[-1] > st and c[-1] > e9:
        return {"close": round(c[-1], 2), "supertrend": round(st, 2)}
    return None


@scan("lower_highs", "4 bars of lower highs and lower lows with falling RSI (still >= 50)")
def lower_highs(df: pd.DataFrame) -> dict | None:
    h, l = df["High"].iloc[-4:].to_numpy(), df["Low"].iloc[-4:].to_numpy()
    r = rsi(df["Close"]).iloc[-4:].to_numpy()
    if np.all(np.diff(h) < 0) and np.all(np.diff(l) < 0) and np.all(np.diff(r) < 0) and r[-1] >= 50:
        return {"close": round(df["Close"].iloc[-1], 2), "rsi": round(r[-1], 1)}
    return None


@scan("rising_3d", "Closed up at least N% on each of the last 3 days, last candle bullish")
def rising_3d(df: pd.DataFrame, min_pct: float = 2.0) -> dict | None:
    c = df["Close"]
    chg = (c.pct_change() * 100).iloc[-3:]
    if (chg >= min_pct).all() and df["Close"].iloc[-1] > df["Open"].iloc[-1]:
        return {"close": round(c.iloc[-1], 2), "chg": "/".join(f"{x:.1f}" for x in chg)}
    return None


@scan("super_gainer", "One-day gain of at least N%")
def super_gainer(df: pd.DataFrame, pct: float = 15.0) -> dict | None:
    chg = (df["Close"].iloc[-1] / df["Close"].iloc[-2] - 1) * 100
    if chg >= pct:
        return {"close": round(df["Close"].iloc[-1], 2), "chg_pct": round(chg, 1)}
    return None


@scan("gap_up", "Opened above the previous day's high")
def gap_up(df: pd.DataFrame) -> dict | None:
    if df["Open"].iloc[-1] > df["High"].iloc[-2]:
        gap = (df["Open"].iloc[-1] / df["High"].iloc[-2] - 1) * 100
        return {"close": round(df["Close"].iloc[-1], 2), "gap_pct": round(gap, 2)}
    return None


@scan("ma_reversal", "Moving average (20/50/200) turned up and price is hugging it from above")
def ma_reversal(df: pd.DataFrame, lengths=(20, 50, 200), pct: float = 2.0) -> dict | None:
    c = df["Close"]
    hits = []
    for n in lengths:
        if len(df) < n + 5:
            continue
        ma = sma(c, n)
        v = ma.iloc[-4:].to_numpy()
        turned_up = v[3] >= v[2] >= v[1] and v[1] < v[0]
        near = ((c.iloc[-4:] - ma.iloc[-4:]).abs() <= ma.iloc[-4:] * pct / 100).all()
        if turned_up and near and c.iloc[-1] >= ma.iloc[-1]:
            hits.append(str(n))
    if hits:
        return {"close": round(c.iloc[-1], 2), "ma": ",".join(hits)}
    return None


@scan("golden_cross", "SMA50 crosses above SMA200 within the last N bars")
def golden_cross(df: pd.DataFrame, within: int = 3) -> dict | None:
    c = df["Close"]
    diff = sma(c, 50) - sma(c, 200)
    if ((diff.shift() <= 0) & (diff > 0)).iloc[-within:].any():
        return {"close": round(c.iloc[-1], 2), "sma50": round(sma(c, 50).iloc[-1], 2),
                "sma200": round(sma(c, 200).iloc[-1], 2)}
    return None


@scan("ma_cross", "Close crosses above its SMA (default 50) today")
def ma_cross(df: pd.DataFrame, length: int = 50) -> dict | None:
    c, ma = df["Close"], sma(df["Close"], length)
    if c.iloc[-1] > ma.iloc[-1] and c.iloc[-2] <= ma.iloc[-2]:
        return {"close": round(c.iloc[-1], 2), f"sma{length}": round(ma.iloc[-1], 2)}
    return None


@scan("trendline_support", "Price sits on a rising support trendline fitted to the lows")
def trendline_support(df: pd.DataFrame, lookback: int = 250, points: int = 30,
                      band_pct: float = 5.0, min_slope_pct: float = 0.05) -> dict | None:
    # PKScreener's slope test (> 0.15 price units per day) depends on the share price;
    # here the slope is a % of the current price per bar.
    d = df.iloc[-lookback:]
    x = np.arange(len(d), dtype=float)
    lows = d["Low"].to_numpy(float)
    idx = np.arange(len(d))
    while len(idx) > points:
        slope, icpt = np.polyfit(x[idx], lows[idx], 1)
        keep = idx[lows[idx] < slope * x[idx] + icpt]
        if len(keep) < 3 or len(keep) == len(idx):
            break
        idx = keep
    if len(idx) < 3:
        return None
    slope, icpt = np.polyfit(x[idx], d["Close"].to_numpy(float)[idx], 1)
    support = slope * x[-1] + icpt
    close = d["Close"].iloc[-1]
    on_line = abs(close - support) <= support * band_pct / 100
    if support > 0 and on_line and slope / close * 100 >= min_slope_pct:
        return {"close": round(close, 2), "support": round(support, 2),
                "slope_pct_per_bar": round(slope / close * 100, 3)}
    return None
