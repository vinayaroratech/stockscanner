from __future__ import annotations

from itertools import pairwise

import pandas as pd

from ..indicators import bollinger, ema, keltner, sma, swing_highs
from .base import scan


@scan("nr7", "Narrowest range of the last 7 bars")
def nr7(df: pd.DataFrame) -> dict | None:
    rng = (df["High"] - df["Low"]).iloc[-7:]
    if rng.iloc[-1] == rng.min() and rng.iloc[-1] < rng.iloc[:-1].min():
        return {"close": round(df["Close"].iloc[-1], 2), "range": round(rng.iloc[-1], 2)}
    return None


@scan("inside_bar", "Today's high/low sit inside yesterday's range")
def inside_bar(df: pd.DataFrame) -> dict | None:
    h, l = df["High"], df["Low"]
    if h.iloc[-1] < h.iloc[-2] and l.iloc[-1] > l.iloc[-2]:
        return {"close": round(df["Close"].iloc[-1], 2),
                "mother_high": round(h.iloc[-2], 2), "mother_low": round(l.iloc[-2], 2)}
    return None


def _squeeze_series(df: pd.DataFrame) -> pd.DataFrame:
    _, bu, bl = bollinger(df["Close"], 20, 2.0)
    _, ku, kl = keltner(df, 20, 1.5)
    out = pd.DataFrame({"sqz": (kl < bl) & (bl < bu) & (bu < ku), "bu": bu, "bl": bl})
    return out


@scan("ttm_squeeze_release", "Coming out of a Bollinger/Keltner squeeze with price nearer the upper band")
def ttm_squeeze_release(df: pd.DataFrame) -> dict | None:
    s = _squeeze_series(df)
    if s["sqz"].iloc[-3] and not s["sqz"].iloc[-1]:
        c = df["Close"].iloc[-1]
        if abs(s["bu"].iloc[-1] - c) < abs(s["bl"].iloc[-1] - c):
            return {"close": round(c, 2), "upper_band": round(s["bu"].iloc[-1], 2)}
    return None


@scan("ttm_squeeze_on", "Bollinger bands inside Keltner channels for the last 3 bars (energy building)")
def ttm_squeeze_on(df: pd.DataFrame) -> dict | None:
    s = _squeeze_series(df)
    if s["sqz"].iloc[-3:].all():
        return {"close": round(df["Close"].iloc[-1], 2)}
    return None


@scan("vcp_minervini", "Volatility contraction: shrinking pullbacks in a Stage-2 uptrend, volume drying up")
def vcp_minervini(df: pd.DataFrame, window: int = 90, order: int = 10) -> dict | None:
    """Follows PKScreener's checks: weekly EMA13 > EMA26 > SMA50; each pullback <= 70% of the
    previous one; quiet volume in the last pullback; price within 10% of the 20-day high;
    close > SMA50 > SMA150 > SMA200; and today's volume 20% above the 10-day average."""
    if len(df) < 250:
        return None
    wk = df.resample("W-FRI").agg({"Open": "first", "High": "max", "Low": "min",
                                   "Close": "last", "Volume": "sum"}).dropna()
    if len(wk) < 50:
        return None
    if not (ema(wk["Close"], 13).iloc[-1] > ema(wk["Close"], 26).iloc[-1] > sma(wk["Close"], 50).iloc[-1]):
        return None

    recent = df.iloc[-window:]
    highs, lows = recent["High"].to_numpy(float), recent["Low"].to_numpy(float)
    # merge peaks closer than `order` bars (flat tops) into the single highest one
    merged: list[int] = []
    for p in swing_highs(highs, order):
        if merged and p - merged[-1] < order:
            if highs[p] > highs[merged[-1]]:
                merged[-1] = p
        else:
            merged.append(p)
    peaks = merged[-4:]
    if len(peaks) < 3:
        return None
    pullbacks = []
    for a, b in pairwise(peaks):
        pullbacks.append((highs[a] - lows[a:b + 1].min()) / highs[a] * 100)
    if len(pullbacks) < 2 or any(p <= 0 for p in pullbacks):
        return None
    if any(pullbacks[i] / pullbacks[i - 1] > 0.70 for i in range(1, len(pullbacks))):
        return None

    vol = recent["Volume"]
    last_leg = vol.iloc[peaks[-2]:peaks[-1] + 1].mean()
    up = recent["Close"].iloc[-10:] > recent["Close"].shift().iloc[-10:]
    up_vol = vol.iloc[-10:][up].mean() if up.any() else last_leg
    if last_leg / up_vol > 0.7:
        return None

    c = df["Close"]
    near_high = c.iloc[-1] > 0.9 * df["High"].iloc[-20:].max()
    s50, s150, s200 = (sma(c, n).iloc[-1] for n in (50, 150, 200))
    surge = df["Volume"].iloc[-1] > 1.2 * df["Volume"].iloc[-11:-1].mean()
    if near_high and c.iloc[-1] > s50 > s150 > s200 and surge:
        return {"close": round(c.iloc[-1], 2),
                "pullbacks_pct": "->".join(f"{p:.1f}" for p in pullbacks)}
    return None
