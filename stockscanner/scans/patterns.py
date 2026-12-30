from __future__ import annotations

from dataclasses import dataclass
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



# ---------------------------------------------------------------- VCP (Minervini)
#
# A volatility contraction pattern is a base in an uptrend where each pullback is shallower
# than the one before, with volume drying up, until price breaks out above the base's last
# high (the pivot) on heavy volume. Two scans share the base detection:
#   vcp_setup      the base is still forming below the pivot (watch list)
#   vcp_minervini  today is the breakout day itself
# The base is measured on the bars *before* today, so a stale base that price broke out of
# weeks ago, or a high-volume down day, cannot qualify (see tests/test_new_scans.py).

@dataclass
class _VCPBase:
    pivot: float                 # high of the last contraction; the breakout level
    pullbacks: list[float]       # % depth of each contraction, oldest first (last = current)
    dry_ratio: float             # volume in the current contraction / earlier in the base


def _stage2(df: pd.DataFrame) -> bool:
    """Weekly EMA13 > EMA26 > SMA50, and close > SMA50 > SMA150 > SMA200 (Minervini's template)."""
    wk = df.resample("W-FRI").agg({"Open": "first", "High": "max", "Low": "min",
                                   "Close": "last", "Volume": "sum"}).dropna()
    if len(wk) < 50:
        return False
    if not (ema(wk["Close"], 13).iloc[-1] > ema(wk["Close"], 26).iloc[-1] > sma(wk["Close"], 50).iloc[-1]):
        return False
    c = df["Close"]
    s50, s150, s200 = (sma(c, n).iloc[-1] for n in (50, 150, 200))
    return bool(c.iloc[-1] > s50 > s150 > s200)


def _vcp_base(df: pd.DataFrame, window: int, order: int, max_ratio: float = 0.70,
              max_dry: float = 0.80) -> _VCPBase | None:
    """The contraction base in the `window` bars before today, or None.

    - At least 3 swing highs (closer than `order` bars merged), so at least 2 completed
      pullbacks, each no deeper than `max_ratio` times the one before.
    - The current contraction (from the last swing high to yesterday) is shallower still.
    - No close above the pivot since the last swing high: the breakout hasn't happened yet.
    - Volume in the current contraction is at most `max_dry` times volume earlier in the base.
    """
    if len(df) < 250 or len(df) < window + 1:
        return None
    base = df.iloc[-window - 1:-1]
    highs, lows = base["High"].to_numpy(float), base["Low"].to_numpy(float)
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
    pullbacks = [(highs[a] - lows[a:b + 1].min()) / highs[a] * 100 for a, b in pairwise(peaks)]
    if any(p <= 0 for p in pullbacks):
        return None
    if any(pullbacks[i] > max_ratio * pullbacks[i - 1] for i in range(1, len(pullbacks))):
        return None

    last = peaks[-1]
    pivot = highs[last]
    after = base.iloc[last + 1:]
    if after.empty or (after["Close"] > pivot).any():
        return None
    current = (pivot - after["Low"].min()) / pivot * 100
    if current >= pullbacks[-1]:
        return None
    earlier = base["Volume"].iloc[:last + 1].mean()
    dry = after["Volume"].mean() / earlier if earlier > 0 else float("inf")
    if dry > max_dry:
        return None
    return _VCPBase(pivot=float(pivot), pullbacks=[*pullbacks, current], dry_ratio=float(dry))


def _fmt_pullbacks(p: list[float]) -> str:
    return "->".join(f"{x:.1f}" for x in p)


@scan("vcp_minervini", "VCP breakout: first close above the pivot of a volatility contraction, on volume")
def vcp_minervini(df: pd.DataFrame, window: int = 90, order: int = 10, vol_mult: float = 1.5,
                  max_extension_pct: float = 5.0) -> dict | None:
    """Breakout day of a VCP: today closes above the pivot for the first time, no more than
    `max_extension_pct` above it, as a green candle closing in the upper half of its range,
    on volume at least `vol_mult` times the 50-day average, in a Stage-2 uptrend."""
    b = _vcp_base(df, window, order)
    if b is None:
        return None
    o, h, l, c = (float(df[k].iloc[-1]) for k in ("Open", "High", "Low", "Close"))
    if not b.pivot < c <= b.pivot * (1 + max_extension_pct / 100):
        return None
    if c <= o or (h > l and (c - l) / (h - l) < 0.5):
        return None
    avg50 = df["Volume"].iloc[-51:-1].mean()
    vol_ratio = df["Volume"].iloc[-1] / avg50 if avg50 > 0 else 0.0
    if vol_ratio < vol_mult or not _stage2(df):
        return None
    return {"close": round(c, 2), "pivot": round(b.pivot, 2),
            "above_pivot_pct": round((c / b.pivot - 1) * 100, 2),
            "pullbacks_pct": _fmt_pullbacks(b.pullbacks), "vol_ratio": round(vol_ratio, 2)}


@scan("vcp_setup", "VCP forming: tightening pullbacks just below the pivot, volume drying up (watch list)")
def vcp_setup(df: pd.DataFrame, window: int = 90, order: int = 10, max_below_pct: float = 8.0) -> dict | None:
    """A VCP base that hasn't broken out: today's close is at or below the pivot and within
    `max_below_pct` of it, the current contraction (including today) is the shallowest so far,
    volume is drying up, and the stock is in a Stage-2 uptrend."""
    b = _vcp_base(df, window, order)
    if b is None:
        return None
    c, low = float(df["Close"].iloc[-1]), float(df["Low"].iloc[-1])
    if c > b.pivot or c < b.pivot * (1 - max_below_pct / 100):
        return None
    current = max(b.pullbacks[-1], (b.pivot - low) / b.pivot * 100)
    if current >= b.pullbacks[-2] or not _stage2(df):
        return None
    return {"close": round(c, 2), "pivot": round(b.pivot, 2),
            "below_pivot_pct": round((1 - c / b.pivot) * 100, 2),
            "pullbacks_pct": _fmt_pullbacks([*b.pullbacks[:-1], current]),
            "vol_dry_ratio": round(b.dry_ratio, 2)}
