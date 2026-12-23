from __future__ import annotations

import numpy as np
import pandas as pd

from ..indicators import (
    atr_trailing_stop,
    cci,
    ichimoku,
    macd,
    mfi,
    psar,
    rsi,
    sma,
    swing_highs,
    swing_lows,
)
from .base import scan


@scan("rsi_macd", "MACD bullish crossover in last N bars with RSI above threshold")
def rsi_macd(df: pd.DataFrame, rsi_min: float = 50.0, cross_within: int = 3) -> dict | None:
    close = df["Close"]
    hist = macd(close)[2]
    r = rsi(close).iloc[-1]
    crossed = ((hist.shift() <= 0) & (hist > 0)).iloc[-cross_within:].any()
    if crossed and hist.iloc[-1] > 0 and r >= rsi_min:
        return {"close": round(close.iloc[-1], 2), "rsi": round(r, 1),
                "macd_hist": round(hist.iloc[-1], 3)}
    return None


@scan("rsi_range", "RSI(14) within a range (default 55-75: strong but not extreme)")
def rsi_range(df: pd.DataFrame, min_rsi: float = 55.0, max_rsi: float = 75.0) -> dict | None:
    r = rsi(df["Close"]).iloc[-1]
    if min_rsi <= r <= max_rsi:
        return {"close": round(df["Close"].iloc[-1], 2), "rsi": round(r, 1)}
    return None


@scan("rsi_rising", "RSI turning up from oversold (<= 35) for 1-2 bars")
def rsi_rising(df: pd.DataFrame, level: float = 35.0) -> dict | None:
    r = rsi(df["Close"])
    r0, r1, r2 = r.iloc[-1], r.iloc[-2], r.iloc[-3]
    if (r2 <= level and r1 > r2 and r0 > r1) or (r1 <= level and r0 > r1):
        return {"close": round(df["Close"].iloc[-1], 2), "rsi": round(r0, 1)}
    return None


@scan("rsi_ma_cross", "RSI(14) crosses above its 9-bar average")
def rsi_ma_cross(df: pd.DataFrame, ma_len: int = 9) -> dict | None:
    r = rsi(df["Close"])
    m = sma(r, ma_len)
    if r.iloc[-1] >= m.iloc[-1] and r.iloc[-2] < m.iloc[-2]:
        return {"close": round(df["Close"].iloc[-1], 2), "rsi": round(r.iloc[-1], 1)}
    return None


@scan("rsi_divergence", "Price/RSI divergence between the last two swing lows (bullish) or highs (bearish)")
def rsi_divergence(df: pd.DataFrame, lookback: int = 14, order: int = 2) -> dict | None:
    data = df.iloc[-(lookback + 4):]
    closes, rs = data["Close"].to_numpy(float), rsi(df["Close"]).iloc[-(lookback + 4):].to_numpy()
    lows, highs = swing_lows(closes, order), swing_highs(closes, order)
    if len(lows) >= 2 and closes[lows[-1]] < closes[lows[-2]] and rs[lows[-1]] > rs[lows[-2]]:
        return {"close": round(closes[-1], 2), "type": "bullish"}
    if len(highs) >= 2 and closes[highs[-1]] > closes[highs[-2]] and rs[highs[-1]] < rs[highs[-2]]:
        return {"close": round(closes[-1], 2), "type": "bearish"}
    return None


@scan("cci_range", "CCI(14) within a range (default above 100)")
def cci_range(df: pd.DataFrame, min_cci: float = 100.0, max_cci: float = 400.0) -> dict | None:
    c = cci(df).iloc[-1]
    if min_cci <= c <= max_cci:
        return {"close": round(df["Close"].iloc[-1], 2), "cci": round(c, 1)}
    return None


@scan("macd_hist_neg", "MACD histogram below zero (often combined with reversal scans)")
def macd_hist_neg(df: pd.DataFrame) -> dict | None:
    h = macd(df["Close"])[2].iloc[-1]
    if h < 0:
        return {"close": round(df["Close"].iloc[-1], 2), "macd_hist": round(h, 3)}
    return None


@scan("high_momentum", "RSI, MFI and CCI all strong (or RSI/MFI >= 50 above SMA7 and SMA20)")
def high_momentum(df: pd.DataFrame, strict: bool = False) -> dict | None:
    close = df["Close"]
    r, m, c = rsi(close).iloc[-1], mfi(df).iloc[-1], cci(df).iloc[-1]
    chg = (close.iloc[-1] / close.iloc[-2] - 1) * 100
    strong = chg >= 1 and r >= 68 and m >= 68 and c >= 110
    steady = (not strict and r >= 50 and m >= 50
              and close.iloc[-1] >= sma(close, 7).iloc[-1] and close.iloc[-1] >= sma(close, 20).iloc[-1])
    if strong or steady:
        return {"close": round(close.iloc[-1], 2), "rsi": round(r, 1), "mfi": round(m, 1),
                "cci": round(c, 1)}
    return None


@scan("psar_rsi_reversal", "Price flips above Parabolic SAR while RSI turns up from <= 50")
def psar_rsi_reversal(df: pd.DataFrame, min_rsi: float = 50.0) -> dict | None:
    p, c, r = psar(df), df["Close"], rsi(df["Close"])
    if (p.iloc[-2] >= c.iloc[-2] and c.iloc[-1] >= p.iloc[-1]
            and r.iloc[-2] <= min_rsi and r.iloc[-1] >= r.iloc[-2]):
        return {"close": round(c.iloc[-1], 2), "psar": round(p.iloc[-1], 2), "rsi": round(r.iloc[-1], 1)}
    return None


@scan("atr_trailing_buy", "Price crosses above its ATR trailing stop (UT-Bot style buy)")
def atr_trailing_buy(df: pd.DataFrame, key_value: float = 1.0, period: int = 10) -> dict | None:
    stop, c = atr_trailing_stop(df, key_value, period), df["Close"]
    if c.iloc[-1] > stop.iloc[-1] and c.iloc[-2] <= stop.iloc[-2]:
        return {"close": round(c.iloc[-1], 2), "stop": round(stop.iloc[-1], 2)}
    return None


@scan("short_term_bullish", "Above the Ichimoku cloud, Tenkan > Kijun, RSI > 50, close > SMA50 > SMA200")
def short_term_bullish(df: pd.DataFrame) -> dict | None:
    # Simplified from PKScreener: its StochRSI-crossover step reads fixed row numbers,
    # which is fragile, so it is left out here.
    tenkan, kijun, a, b = ichimoku(df)
    c = df["Close"]
    if np.isnan(a.iloc[-1]) or np.isnan(b.iloc[-1]):   # cloud needs 78 bars of history
        return None
    top = max(a.iloc[-1], b.iloc[-1])
    s50, s200 = sma(c, 50).iloc[-1], sma(c, 200).iloc[-1]
    r = rsi(c).iloc[-1]
    if (c.iloc[-1] > top and tenkan.iloc[-1] > kijun.iloc[-1] and r > 50
            and c.iloc[-1] > s50 and (np.isnan(s200) or s50 > s200)):
        return {"close": round(c.iloc[-1], 2), "cloud_top": round(top, 2), "rsi": round(r, 1)}
    return None
