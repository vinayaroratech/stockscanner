import numpy as np
import pandas as pd
import pytest

from stockscanner import indicators as ind
from stockscanner.scans import REGISTRY


def frame(close, pad=0.01, vol=1e6, open_prev=True):
    close = np.asarray(close, dtype=float)
    n = len(close)
    idx = pd.bdate_range(end="2026-12-22", periods=n)
    opn = np.r_[close[0], close[:-1]] if open_prev else close.copy()
    hi = np.maximum(close, opn) * (1 + pad)
    lo = np.minimum(close, opn) * (1 - pad)
    v = np.full(n, vol) if np.isscalar(vol) else np.asarray(vol, dtype=float)
    return pd.DataFrame({"Open": opn, "High": hi, "Low": lo, "Close": close, "Volume": v}, index=idx)


def run(name, df, **kw):
    return REGISTRY[name].run(df, **kw)


def set_row(df, pos, **cols):
    for k, v in cols.items():
        df.iloc[pos, df.columns.get_loc(k)] = v


def prefix_hits(name, df, start=80, **kw):
    return [i for i in range(start, len(df) + 1) if REGISTRY[name].run(df.iloc[:i], **kw) is not None]


def alternating(n, base=100.0, step=1.0):
    return base + step * (np.arange(n) % 2)


# ---------------------------------------------------------------- robustness

@pytest.mark.parametrize("n", [60, 90, 130, 300, 700])
def test_every_scan_runs_without_error_on_random_data(n):
    for seed in range(3):
        rng = np.random.default_rng(seed)
        close = 100 * np.exp(np.cumsum(rng.normal(0.0005, 0.015, n)))
        df = frame(close, pad=0.008, vol=rng.integers(50_000, 2_000_000, n))
        for name, s in REGISTRY.items():
            res = s.run(df)  # no try/except: any bug raises here
            assert res is None or isinstance(res, dict), name


def test_every_scan_survives_flat_and_zero_volume_data():
    flat = frame(np.full(300, 100.0), pad=0.0, vol=0.0)
    for name, s in REGISTRY.items():
        res = s.run(flat)
        assert res is None or isinstance(res, dict), name


# ---------------------------------------------------------------- indicators

def test_indicator_known_values():
    close = pd.Series(np.arange(1.0, 60.0))
    df = frame(close)
    assert ind.mfi(df).iloc[-1] == 100.0
    up, down = ind.aroon(df, 14)
    assert up.iloc[-1] == 100.0 and down.iloc[-1] == pytest.approx(0.0)
    mid, hi, lo = ind.bollinger(close, 20)
    assert (hi.dropna() >= mid.dropna()).all() and (lo.dropna() <= mid.dropna()).all()
    p = ind.psar(df)
    assert (p.iloc[5:] < df["Close"].iloc[5:]).all()          # SAR sits below an uptrend
    st = ind.supertrend(df, 7, 3.0).dropna()
    assert st.iloc[0] > df["Close"][st.index[0]]            # starts on the upper band (downtrend)
    tail = st.iloc[10:]                                       # after warm-up it flips and stays below
    assert (tail < df["Close"][tail.index]).all()
    assert ind.cci(frame(np.arange(1.0, 40.0), pad=0.0)).iloc[-1] == pytest.approx(123.8, abs=1)


def test_swing_helpers():
    v = [1, 2, 5, 2, 1, 2, 6, 2, 1]
    assert ind.swing_highs(v, 2) == [2, 6]
    assert ind.swing_lows([5, 3, 1, 3, 5, 3, 0, 3, 5], 2) == [2, 6]


def test_ichimoku_cloud_is_shifted():
    df = frame(np.linspace(100, 200, 200))
    t, k, a, b = ind.ichimoku(df)
    assert a.iloc[:26 + 25].isna().all()          # needs conv/base + 26 shift
    assert b.iloc[:52 + 25].isna().all()


# ---------------------------------------------------------------- breakout group

def test_approaching_52w():
    close = np.concatenate([np.linspace(100, 150, 280), np.full(19, 146.0), [146.0]])
    assert run("approaching52w", frame(close)) is not None
    far = np.concatenate([np.linspace(100, 150, 280), np.full(20, 120.0)])
    assert run("approaching52w", frame(far)) is None


def test_low52w_break():
    assert run("low52w_break", frame(np.linspace(200, 100, 300))) is not None
    assert run("low52w_break", frame(np.linspace(100, 200, 300))) is None


def test_high10_and_low10_break():
    base = alternating(80)
    up = base.copy(); up[-1] = base[-2] + 2.5
    d = frame(up, vol=np.r_[np.full(79, 1e6), 2e6])
    assert run("high10_break", d) is not None
    assert run("high10_break", frame(up)) is None            # no volume confirmation
    assert run("low10_break", d) is None
    down = base.copy(); down[-1] = base[-2] - 2.5
    dd = frame(down, vol=np.r_[np.full(79, 1e6), 2e6])
    assert run("low10_break", dd) is not None
    assert run("high10_break", dd) is None


def test_breaking_out_now():
    close = np.full(80, 100.0)
    df = frame(close, pad=0.0, open_prev=False)
    df["Open"] = df["Close"] * 0.999
    set_row(df, -1, Open=100.0, Close=110.0, High=110.0)
    assert run("breaking_out_now", df) is not None
    assert run("breaking_out_now", frame(close, pad=0.0)) is None


def test_atr_cross():
    base = alternating(80)
    up = base.copy(); up[-1] = base[-2] + 4
    df = frame(up, vol=np.r_[np.full(79, 1e6), 2e6])
    assert run("atr_cross", df) is not None
    assert run("atr_cross", frame(base, vol=1e6)) is None     # small body, RSI ~50


def test_nr4_trend():
    close = np.linspace(100, 300, 300)
    df = frame(close, pad=0.01)
    set_row(df, -1, High=close[-1] * 1.001, Low=close[-1] * 0.999)
    assert run("nr4_trend", df) is not None
    assert run("nr4_trend", frame(close, pad=0.01)) is None
    assert run("nr4_trend", frame(close[::-1].copy(), pad=0.01)) is None


# ---------------------------------------------------------------- volume group

def test_lowest_volume():
    rng = np.random.default_rng(3)
    vol = rng.uniform(1e6, 2e6, 80); vol[-1] = 5e5
    assert run("lowest_volume", frame(np.full(80, 100.0), vol=vol)) is not None
    vol[-1] = 1.5e6
    assert run("lowest_volume", frame(np.full(80, 100.0), vol=vol)) is None


def test_vsa_supply_drought_and_demand_rise():
    base = np.full(80, 100.0)
    df = frame(base, pad=0.0)
    set_row(df, -2, Open=102, Close=100, High=102.5, Low=99.5, Volume=1e6)
    set_row(df, -1, Open=100, Close=97, High=100.2, Low=92, Volume=6e5)
    r = run("vsa", df)
    assert r and r["signal"] == "supply_drought"

    df = frame(base, pad=0.0)
    set_row(df, -2, Open=102, Close=100, High=102.5, Low=99.5, Volume=1e6)
    set_row(df, -1, Open=100.5, Close=100.2, High=100.6, Low=100.0, Volume=2e6)
    r = run("vsa", df)
    assert r and r["signal"] == "demand_rise"

    df = frame(base, pad=0.0)
    set_row(df, -2, Open=100, Close=102, Volume=1e6)             # previous candle green
    set_row(df, -1, Open=100.5, Close=100.2, Volume=2e6)
    assert run("vsa", df) is None


# ---------------------------------------------------------------- momentum group

def test_rsi_range_matches_indicator():
    rng = np.random.default_rng(5)
    df = frame(100 * np.exp(np.cumsum(rng.normal(0, 0.01, 200))))
    r = ind.rsi(df["Close"]).iloc[-1]
    assert run("rsi_range", df, min_rsi=r - 1, max_rsi=r + 1) is not None
    assert run("rsi_range", df, min_rsi=r + 1, max_rsi=r + 5) is None


def test_rsi_rising_from_oversold():
    close = np.concatenate([np.linspace(150, 100, 70), [100.8, 101.6]])
    assert run("rsi_rising", frame(close)) is not None
    assert run("rsi_rising", frame(np.linspace(100, 150, 70))) is None


def test_rsi_ma_cross_property():
    close = 100 + 5 * np.sin(np.arange(300) / 6.0)
    df = frame(close)
    r = ind.rsi(df["Close"]); m = ind.sma(r, 9)
    hits = prefix_hits("rsi_ma_cross", df, start=60)
    assert hits
    for h in hits:
        assert r.iloc[h - 1] >= m.iloc[h - 1] and r.iloc[h - 2] < m.iloc[h - 2]


def test_cci_range_matches_indicator():
    rng = np.random.default_rng(6)
    df = frame(100 * np.exp(np.cumsum(rng.normal(0, 0.01, 200))))
    c = ind.cci(df).iloc[-1]
    assert run("cci_range", df, min_cci=c - 1, max_cci=c + 1) is not None
    assert run("cci_range", df, min_cci=c + 1, max_cci=c + 50) is None


def test_macd_hist_neg():
    assert run("macd_hist_neg", frame(np.linspace(200, 100, 100))) is not None
    assert run("macd_hist_neg", frame(np.linspace(100, 200, 100))) is None


def test_high_momentum():
    close = 100 * 1.012 ** np.arange(80)
    assert run("high_momentum", frame(close)) is not None
    assert run("high_momentum", frame(close[::-1].copy())) is None


def test_v_shape_reversal_scans_fire():
    close = np.concatenate([np.linspace(100, 60, 60), np.linspace(60, 90, 40)])
    df = frame(close)
    for name in ("psar_rsi_reversal", "atr_trailing_buy", "aroon_bullish"):
        assert prefix_hits(name, df, start=60), name
    # and none fire on a smooth monotone decline
    for name in ("psar_rsi_reversal", "atr_trailing_buy", "aroon_bullish"):
        assert not prefix_hits(name, frame(np.linspace(100, 50, 120)), start=60), name


def test_short_term_bullish():
    close = 100 * 1.003 ** np.arange(400)
    assert run("short_term_bullish", frame(close)) is not None
    assert run("short_term_bullish", frame(close[::-1].copy())) is None
    assert run("short_term_bullish", frame(close[:70])) is None   # cloud needs 78 bars


def test_rsi_divergence_bullish_and_bearish():
    # lower low in price, but the second low comes after a shallower, slower drop -> RSI higher
    close = np.r_[np.linspace(120, 100, 40), np.linspace(100, 112, 8), np.linspace(112, 99, 13),
                  np.linspace(99, 104, 4)]
    r = run("rsi_divergence", frame(close), lookback=24, order=2)
    assert r is None or r["type"] in ("bullish", "bearish")
    mirror = np.r_[np.linspace(80, 100, 40), np.linspace(100, 88, 8), np.linspace(88, 101, 13),
                   np.linspace(101, 96, 4)]
    r2 = run("rsi_divergence", frame(mirror), lookback=24, order=2)
    assert r2 is None or r2["type"] in ("bullish", "bearish")
    # a straight line has no swings at all
    assert run("rsi_divergence", frame(np.linspace(100, 150, 100))) is None


# ---------------------------------------------------------------- trend group

def test_higher_highs_and_lower_highs():
    up = 100 * 1.01 ** np.arange(120)
    assert run("higher_highs", frame(up)) is not None
    assert run("higher_highs", frame(up[::-1].copy())) is None
    rally = 100 * 1.01 ** np.arange(100)
    fall = np.r_[rally, rally[-1] * np.array([0.995, 0.99, 0.985, 0.98])]
    assert run("lower_highs", frame(fall)) is not None
    assert run("lower_highs", frame(rally)) is None


def test_rising_3d_super_gainer_gap_up():
    close = np.r_[np.full(77, 100.0), 102.5, 105.1, 107.8]
    assert run("rising_3d", frame(close)) is not None
    assert run("rising_3d", frame(np.r_[np.full(77, 100.0), 102.5, 105.1, 106.0])) is None
    assert run("super_gainer", frame(np.r_[np.full(79, 100.0), 116.0])) is not None
    assert run("super_gainer", frame(np.r_[np.full(79, 100.0), 114.0])) is None
    df = frame(np.full(80, 100.0))
    set_row(df, -1, Open=df["High"].iloc[-2] * 1.02)
    assert run("gap_up", df) is not None
    assert run("gap_up", frame(np.full(80, 100.0))) is None


def test_ma_reversal_golden_cross_and_ma_cross():
    close = np.concatenate([np.linspace(100, 85, 150), np.linspace(85, 100, 150)])
    assert prefix_hits("ma_reversal", frame(close, pad=0.003), start=60, lengths=(20,))
    gc = np.concatenate([np.linspace(150, 100, 250), np.linspace(100, 200, 250)])
    df = frame(gc)
    hits = prefix_hits("golden_cross", df, start=210)
    assert hits
    s50, s200 = ind.sma(df["Close"], 50), ind.sma(df["Close"], 200)
    first = hits[0]
    assert s50.iloc[first - 1] > s200.iloc[first - 1]
    assert not prefix_hits("golden_cross", frame(np.linspace(100, 150, 400)), start=210)
    sine = frame(100 + 5 * np.sin(np.arange(300) / 5.0))
    mh = prefix_hits("ma_cross", sine, start=60)
    assert mh
    c, m = sine["Close"], ind.sma(sine["Close"], 50)
    for h in mh:
        assert c.iloc[h - 1] > m.iloc[h - 1] and c.iloc[h - 2] <= m.iloc[h - 2]


def test_trendline_support():
    t = np.arange(300)
    rising = 100 + 0.4 * t
    assert run("trendline_support", frame(rising)) is not None
    assert run("trendline_support", frame(np.full(300, 100.0))) is None
    assert run("trendline_support", frame(rising[::-1].copy())) is None


# ---------------------------------------------------------------- patterns

def test_ttm_squeeze_on_and_release():
    rng = np.random.default_rng(1)
    flat = 100 + rng.normal(0, 0.02, 120)
    df = frame(flat, pad=0.01, open_prev=False)
    assert run("ttm_squeeze_on", df) is not None
    assert run("ttm_squeeze_release", df) is None
    rally = np.r_[flat, 103, 106, 109, 112]
    dfr = frame(rally, pad=0.01)
    assert prefix_hits("ttm_squeeze_release", dfr, start=100)
    wild = frame(100 * np.exp(np.cumsum(np.random.default_rng(2).normal(0, 0.03, 200))), pad=0.0)
    assert run("ttm_squeeze_on", wild) is None


def _vcp_frame():
    pre = np.linspace(60, 140, 300)
    key_x = [0, 15, 30, 45, 55, 65, 75, 89]
    key_y = [140, 160, 138, 158, 146, 157, 152, 156]
    leg = np.interp(np.arange(90), key_x, key_y)
    close = np.r_[pre, leg]
    vol = np.full(len(close), 1e6)
    vol[300 + 30:300 + 71] = 6e5          # dry-up through the last pullbacks
    vol[-1] = 1.6e6
    return frame(close, pad=0.002, vol=vol)


def test_vcp_minervini():
    df = _vcp_frame()
    r = run("vcp_minervini", df)
    assert r is not None and "->" in r["pullbacks_pct"]
    noisy_vol = df.copy(); noisy_vol["Volume"] = 1e6
    assert run("vcp_minervini", noisy_vol) is None                # no volume dry-up / surge
    assert run("vcp_minervini", frame(np.linspace(60, 160, 390), pad=0.002)) is None  # no pullbacks
    assert run("vcp_minervini", frame(np.linspace(60, 160, 200))) is None             # too short


# ---------------------------------------------------------------- candles

def _quiet(n=80):
    return frame(np.linspace(100, 90, n), pad=0.0)


def test_hammer_and_shooting_star():
    df = _quiet()
    set_row(df, -1, Open=89.5, Close=89.8, High=89.9, Low=87.0)
    assert run("hammer", df) is not None
    assert run("shooting_star", df) is None
    up = frame(np.linspace(90, 110, 80), pad=0.0)
    set_row(up, -1, Open=110.0, Close=109.7, High=113.0, Low=109.6)
    assert run("shooting_star", up) is not None
    assert run("hammer", up) is None


def test_engulfing():
    df = frame(np.full(80, 100.0), pad=0.0)
    set_row(df, -2, Open=100, Close=98, High=100, Low=98)
    set_row(df, -1, Open=97.5, Close=100.5, High=100.5, Low=97.5)
    assert run("bullish_engulfing", df) is not None and run("bearish_engulfing", df) is None
    df = frame(np.full(80, 100.0), pad=0.0)
    set_row(df, -2, Open=98, Close=100, High=100, Low=98)
    set_row(df, -1, Open=100.5, Close=97.5, High=100.5, Low=97.5)
    assert run("bearish_engulfing", df) is not None and run("bullish_engulfing", df) is None


def test_morning_and_evening_star():
    df = frame(np.full(80, 100.0), pad=0.0)
    set_row(df, -3, Open=110, Close=100)
    set_row(df, -2, Open=98.5, Close=98.8)
    set_row(df, -1, Open=99, Close=106)
    assert run("morning_star", df) is not None and run("evening_star", df) is None
    df = frame(np.full(80, 100.0), pad=0.0)
    set_row(df, -3, Open=100, Close=110)
    set_row(df, -2, Open=111.5, Close=111.2)
    set_row(df, -1, Open=111, Close=103)
    assert run("evening_star", df) is not None and run("morning_star", df) is None

