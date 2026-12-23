"""Indicators implemented with pandas/numpy (no TA-Lib dependency).

All functions take daily data ordered oldest -> newest (the last row is the
most recent completed bar).
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def sma(s: pd.Series, n: int) -> pd.Series:
    return s.rolling(n).mean()


def ema(s: pd.Series, n: int) -> pd.Series:
    return s.ewm(span=n, adjust=False).mean()


def rsi(close: pd.Series, n: int = 14) -> pd.Series:
    """Wilder's RSI."""
    delta = close.diff()
    gain = delta.clip(lower=0).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    rs = gain / loss
    out = 100 - 100 / (1 + rs)
    return out.where(loss != 0, 100.0)


def macd(close: pd.Series, fast: int = 12, slow: int = 26, signal: int = 9):
    line = ema(close, fast) - ema(close, slow)
    sig = ema(line, signal)
    return line, sig, line - sig


def true_range(df: pd.DataFrame) -> pd.Series:
    prev_close = df["Close"].shift()
    return pd.concat([df["High"] - df["Low"],
                      (df["High"] - prev_close).abs(),
                      (df["Low"] - prev_close).abs()], axis=1).max(axis=1)


def atr(df: pd.DataFrame, n: int = 14) -> pd.Series:
    return true_range(df).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()


def bollinger(close: pd.Series, n: int = 20, k: float = 2.0):
    mid = close.rolling(n).mean()
    sd = close.rolling(n).std(ddof=0)
    return mid, mid + k * sd, mid - k * sd


def keltner(df: pd.DataFrame, n: int = 20, mult: float = 1.5):
    mid = ema(df["Close"], n)
    a = atr(df, n)
    return mid, mid + mult * a, mid - mult * a


def cci(df: pd.DataFrame, n: int = 14) -> pd.Series:
    tp = (df["High"] + df["Low"] + df["Close"]) / 3
    ma = tp.rolling(n).mean()
    md = tp.rolling(n).apply(lambda x: np.abs(x - x.mean()).mean(), raw=True)
    return (tp - ma) / (0.015 * md)


def mfi(df: pd.DataFrame, n: int = 14) -> pd.Series:
    tp = (df["High"] + df["Low"] + df["Close"]) / 3
    flow = tp * df["Volume"]
    up = tp.diff()
    pos = flow.where(up > 0, 0.0).rolling(n).sum()
    neg = flow.where(up < 0, 0.0).rolling(n).sum()
    out = 100 - 100 / (1 + pos / neg)
    return out.where(neg != 0, 100.0)


def aroon(df: pd.DataFrame, n: int = 14):
    """Return (aroon_up, aroon_down), 0-100."""
    def since_high(x):
        return 100.0 * (n - np.argmax(x[::-1])) / n

    def since_low(x):
        return 100.0 * (n - np.argmin(x[::-1])) / n

    up = df["High"].rolling(n + 1).apply(since_high, raw=True)
    down = df["Low"].rolling(n + 1).apply(since_low, raw=True)
    return up, down


def psar(df: pd.DataFrame, af0: float = 0.02, af_max: float = 0.2) -> pd.Series:
    """Parabolic SAR."""
    high, low = df["High"].to_numpy(float), df["Low"].to_numpy(float)
    n = len(df)
    out = np.zeros(n)
    bull, af, ep = True, af0, high[0]
    out[0] = low[0]
    for i in range(1, n):
        p = out[i - 1] + af * (ep - out[i - 1])
        if bull:
            p = min(p, low[i - 1], low[i - 2] if i >= 2 else low[i - 1])
            if low[i] < p:
                bull, p, ep, af = False, ep, low[i], af0
            elif high[i] > ep:
                ep, af = high[i], min(af + af0, af_max)
        else:
            p = max(p, high[i - 1], high[i - 2] if i >= 2 else high[i - 1])
            if high[i] > p:
                bull, p, ep, af = True, ep, high[i], af0
            elif low[i] < ep:
                ep, af = low[i], min(af + af0, af_max)
        out[i] = p
    return pd.Series(out, index=df.index)


def supertrend(df: pd.DataFrame, n: int = 7, mult: float = 3.0) -> pd.Series:
    """SuperTrend line; price above it = uptrend."""
    a = atr(df, n).to_numpy()
    hl2 = ((df["High"] + df["Low"]) / 2).to_numpy()
    close = df["Close"].to_numpy(float)
    ub, lb = hl2 + mult * a, hl2 - mult * a
    out = np.full(len(df), np.nan)
    start = int(np.argmax(~np.isnan(a))) if (~np.isnan(a)).any() else len(df)
    fub, flb = ub.copy(), lb.copy()
    for i in range(start, len(df)):
        if i == start:
            out[i] = fub[i]
            continue
        fub[i] = ub[i] if (ub[i] < fub[i - 1] or close[i - 1] > fub[i - 1]) else fub[i - 1]
        flb[i] = lb[i] if (lb[i] > flb[i - 1] or close[i - 1] < flb[i - 1]) else flb[i - 1]
        if out[i - 1] == fub[i - 1]:
            out[i] = fub[i] if close[i] <= fub[i] else flb[i]
        else:
            out[i] = flb[i] if close[i] >= flb[i] else fub[i]
    return pd.Series(out, index=df.index)


def ichimoku(df: pd.DataFrame, conv: int = 9, base: int = 26, span_b: int = 52, shift: int = 26):
    """Return (tenkan, kijun, span_a, span_b) with the cloud as drawn at each bar
    (i.e. spans computed `shift` bars earlier)."""
    hi, lo = df["High"], df["Low"]
    tenkan = (hi.rolling(conv).max() + lo.rolling(conv).min()) / 2
    kijun = (hi.rolling(base).max() + lo.rolling(base).min()) / 2
    a = ((tenkan + kijun) / 2).shift(shift)
    b = ((hi.rolling(span_b).max() + lo.rolling(span_b).min()) / 2).shift(shift)
    return tenkan, kijun, a, b


def atr_trailing_stop(df: pd.DataFrame, key_value: float = 1.0, n: int = 10) -> pd.Series:
    """ATR trailing stop (the 'UT Bot' style stop used by PKScreener)."""
    close = df["Close"].to_numpy(float)
    nloss = (key_value * atr(df, n)).to_numpy()
    out = np.full(len(df), np.nan)
    start = int(np.argmax(~np.isnan(nloss))) if (~np.isnan(nloss)).any() else len(df)
    for i in range(start, len(df)):
        if i == start:
            out[i] = close[i] - nloss[i]
            continue
        prev = out[i - 1]
        if close[i] > prev and close[i - 1] > prev:
            out[i] = max(prev, close[i] - nloss[i])
        elif close[i] < prev and close[i - 1] < prev:
            out[i] = min(prev, close[i] + nloss[i])
        elif close[i] > prev:
            out[i] = close[i] - nloss[i]
        else:
            out[i] = close[i] + nloss[i]
    return pd.Series(out, index=df.index)


def swing_highs(values, order: int) -> list[int]:
    """Indices that are the highest within +/- `order` bars (ties allowed)."""
    v = np.asarray(values, dtype=float)
    return [i for i in range(order, len(v) - order) if v[i] >= v[i - order:i + order + 1].max()]


def swing_lows(values, order: int) -> list[int]:
    v = np.asarray(values, dtype=float)
    return [i for i in range(order, len(v) - order) if v[i] <= v[i - order:i + order + 1].min()]
