import numpy as np
import pandas as pd
import pytest

from stockscanner import backtest as bt
from stockscanner.scans import REGISTRY, scan


def frame(n=400, seed=0, drift=0.0):
    rng = np.random.default_rng(seed)
    close = 100 * np.exp(np.cumsum(rng.normal(drift, 0.01, n)))
    idx = pd.bdate_range(end="2026-12-22", periods=n)
    return pd.DataFrame({"Open": close, "High": close * 1.005, "Low": close * 0.995,
                         "Close": close, "Volume": 1e6}, index=idx)


def test_forward_return_entry_next_open_exit_close_h():
    df = frame(30)
    df["Open"] = np.arange(100, 130, dtype=float)
    df["Close"] = np.arange(200, 230, dtype=float)
    f = bt._forward_returns(df, (1, 5), cost=0.0)
    assert f[1].iloc[0] == pytest.approx(df["Close"].iloc[1] / df["Open"].iloc[1] - 1)
    assert f[5].iloc[0] == pytest.approx(df["Close"].iloc[5] / df["Open"].iloc[1] - 1)
    assert np.isnan(f[5].iloc[-1])
    f2 = bt._forward_returns(df, (1,), cost=0.002)
    assert f2[1].iloc[0] == pytest.approx(f[1].iloc[0] - 0.002)


def test_scan_never_sees_future_bars():
    seen = []

    @scan("_probe", "records the last date it sees")
    def probe(df):
        seen.append(df.index[-1])
        return None

    try:
        df = frame(300)
        bt.collect_signals({"X": df}, ["_probe"])
        # the first call must be at bar WARMUP, and each call's last bar == the bar being tested
        assert seen[0] == df.index[bt.WARMUP]
        assert seen == list(df.index[bt.WARMUP:len(df) - 1])
    finally:
        REGISTRY.pop("_probe")


def test_known_signal_returns_and_baseline():
    # price rises exactly 1% per day; a scan that always fires must equal baseline
    n = 320
    close = 100 * 1.01 ** np.arange(n)
    idx = pd.bdate_range(end="2026-12-22", periods=n)
    df = pd.DataFrame({"Open": close, "High": close, "Low": close, "Close": close,
                       "Volume": 1.0}, index=idx)

    @scan("_always", "fires every bar")
    def always(d):
        return {"close": 1}

    try:
        sig, base = bt.collect_signals({"X": df}, ["_always"], cost_bps=0)
        assert len(sig) == n - 1 - bt.WARMUP
        # entry open[t+1], exit close[t+1] -> 1% for h=1 (open == close, next day's close is +1%... same bar)
        assert sig["r1"].iloc[0] == pytest.approx(0.0, abs=1e-12)   # open==close same bar
        assert sig["r5"].dropna().iloc[0] == pytest.approx(1.01 ** 4 - 1)
        s = bt.summarize(sig, base)
        row = s[(s.scan == "_always") & (s.horizon == "5d")].iloc[0]
        assert row["excess"] == pytest.approx(0.0, abs=0.01)
    finally:
        REGISTRY.pop("_always")


def test_parallel_matches_serial():
    data = {f"S{i}": frame(300, seed=i) for i in range(3)}
    names = ["nr7", "inside_bar", "rsi_range"]
    s1, b1 = bt.collect_signals(data, names, workers=1)
    s2, b2 = bt.collect_signals(data, names, workers=2)
    key = ["symbol", "date", "scan"]
    pd.testing.assert_frame_equal(s1.sort_values(key).reset_index(drop=True),
                                  s2.sort_values(key).reset_index(drop=True))
    assert len(b1) == len(b2)


def test_short_history_and_empty_signals():
    sig, base = bt.collect_signals({"X": frame(100)}, ["nr7"])
    assert sig.empty and base.empty
    assert bt.summarize(sig, base).empty


def test_low_sample_flag():
    @scan("_always2", "fires every bar")
    def always(d):
        return {"close": 1}

    try:
        sig, base = bt.collect_signals({"X": frame(300)}, ["_always2"])
        assert len(sig) > 0
        assert bt.summarize(sig, base, min_signals=10_000)["low_sample"].all()
        assert not bt.summarize(sig, base, min_signals=1)["low_sample"].any()
    finally:
        REGISTRY.pop("_always2")
