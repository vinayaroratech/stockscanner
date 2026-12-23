import numpy as np
import pandas as pd
import pytest

from stockscanner.engine import run_scans
from stockscanner.indicators import atr, macd, rsi
from stockscanner.scans import REGISTRY


def make_df(close, high=None, low=None, volume=None):
    close = np.asarray(close, dtype=float)
    n = len(close)
    high = close * 1.01 if high is None else np.asarray(high, dtype=float)
    low = close * 0.99 if low is None else np.asarray(low, dtype=float)
    vol = np.full(n, 1_000_000.0) if volume is None else np.asarray(volume, dtype=float)
    idx = pd.bdate_range(end="2026-12-22", periods=n)
    return pd.DataFrame({"Open": close, "High": high, "Low": low, "Close": close, "Volume": vol}, index=idx)


def test_rsi_bounds_and_trend():
    up = pd.Series(np.arange(1, 100, dtype=float))
    assert rsi(up).iloc[-1] == 100.0
    down = pd.Series(np.arange(100, 1, -1, dtype=float))
    assert rsi(down).iloc[-1] < 1.0
    noisy = pd.Series(100 + np.sin(np.arange(200) / 3) * 5)
    r = rsi(noisy).dropna()
    assert ((r >= 0) & (r <= 100)).all()


def test_macd_hist_identity():
    c = pd.Series(100 + np.cumsum(np.random.default_rng(1).normal(size=200)))
    line, sig, hist = macd(c)
    assert np.allclose(hist, line - sig)


def test_atr_constant_range():
    df = make_df([100] * 50, high=[101] * 50, low=[99] * 50)
    assert atr(df).iloc[-1] == pytest.approx(2.0, rel=1e-6)


def test_breakout52w_hits_and_misses():
    base = np.concatenate([np.linspace(100, 150, 280), np.full(19, 140.0), [160.0]])
    assert REGISTRY["breakout52w"].run(make_df(base)) is not None
    flat_down = np.concatenate([np.linspace(150, 100, 299), [101.0]])
    assert REGISTRY["breakout52w"].run(make_df(flat_down)) is None


def test_volume_spike():
    close = np.concatenate([np.full(79, 100.0), [103.0]])
    vol = np.concatenate([np.full(79, 1e6), [3e6]])
    res = REGISTRY["volume_spike"].run(make_df(close, volume=vol))
    assert res and res["vol_ratio"] == pytest.approx(3.0)
    # same volume surge on a down day must not match
    close_dn = np.concatenate([np.full(79, 100.0), [97.0]])
    assert REGISTRY["volume_spike"].run(make_df(close_dn, volume=vol)) is None


def test_inside_bar_and_nr7():
    n = 80
    close = np.full(n, 100.0)
    high = np.full(n, 102.0)
    low = np.full(n, 98.0)
    high[-1], low[-1] = 100.5, 99.8
    df = make_df(close, high=high, low=low)
    assert REGISTRY["inside_bar"].run(df) is not None
    assert REGISTRY["nr7"].run(df) is not None
    high[-1], low[-1] = 103, 97
    assert REGISTRY["inside_bar"].run(make_df(close, high=high, low=low)) is None


def test_consolidation():
    rng = np.random.default_rng(0)
    wide = 100 + np.cumsum(rng.normal(0, 2, 60))
    tight = 120 + rng.normal(0, 0.3, 20)
    close = np.concatenate([wide, tight])
    pad = np.concatenate([np.full(60, 0.02), np.full(20, 0.002)])  # wide bars, then narrow bars
    df = make_df(close, high=close * (1 + pad), low=close * (1 - pad))
    assert REGISTRY["consolidation"].run(df) is not None
    # tight range but ATR not contracting (always narrow bars) is not a squeeze
    flat = np.full(80, 100.0)
    assert REGISTRY["consolidation"].run(make_df(flat)) is None
    trending = make_df(np.linspace(100, 200, 100))
    assert REGISTRY["consolidation"].run(trending) is None


def test_too_short_history_is_skipped():
    assert REGISTRY["nr7"].run(make_df(np.full(30, 100.0))) is None


def test_engine_any_vs_all():
    close = np.concatenate([np.full(79, 100.0), [103.0]])
    vol = np.concatenate([np.full(79, 1e6), [3e6]])
    data = {"AAA": make_df(close, volume=vol), "BBB": make_df(np.full(80, 100.0))}
    any_res = run_scans(data, ["volume_spike", "nr7"], mode="any")
    assert set(any_res["symbol"]) == {"AAA"}
    all_res = run_scans(data, ["volume_spike", "inside_bar"], mode="all")
    assert all_res.empty
    assert run_scans({}, ["nr7"]).empty
