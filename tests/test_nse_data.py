"""NSE data layer tests. No network: a fake client stands in for NSEClient."""
import datetime as dt

import pandas as pd
import pytest

from stockscanner import cli
from stockscanner.config import ConfigError, load_config
from stockscanner.data.calendar import IST, TradingCalendar, load_calendar
from stockscanner.data.corporate_actions import (
    CorporateActionStore,
    apply_adjustments,
    parse_action,
    parse_actions,
)
from stockscanner.data.nse import NSEError, parse_bhavcopy
from stockscanner.data.quality import check_frame
from stockscanner.data.store import BhavStore, load_history, period_start
from stockscanner.data.universe import NIFTY50, load_universe

HEADER = (" SYMBOL, SERIES, DATE1, PREV_CLOSE, OPEN_PRICE, HIGH_PRICE, LOW_PRICE, LAST_PRICE, "
          "CLOSE_PRICE, AVG_PRICE, TTL_TRD_QNTY, TURNOVER_LACS, NO_OF_TRADES, DELIV_QTY, DELIV_PER")


def bhav_text(day: dt.date, rows: list[tuple]) -> str:
    """rows: (symbol, series, prev, open, high, low, close, volume)"""
    lines = [HEADER]
    for sym, ser, prev, o, h, l, c, v in rows:
        lines.append(f"{sym}, {ser}, {day:%d-%b-%Y}, {prev}, {o}, {h}, {l}, {c}, {c}, {c}, {v}, "
                     f"{v * c / 1e5:.2f}, 100, {v // 2 if v else '-'}, {50.0 if v else '-'}")
    return "\n".join(lines) + "\n"


class FakeClient:
    def __init__(self, files: dict[dt.date, str] | None = None, actions: list[dict] | None = None,
                 holidays: list[dt.date] | None = None, constituents: list[str] | None = None):
        self.files, self.actions = files or {}, actions or []
        self._holidays, self._constituents = holidays or [], constituents
        self.bhav_calls: list[dt.date] = []
        self.action_calls: list[tuple] = []

    def bhavcopy(self, day):
        self.bhav_calls.append(day)
        return parse_bhavcopy(self.files[day]) if day in self.files else None

    def corporate_actions(self, start, end):
        self.action_calls.append((start, end))
        return [a for a in self.actions
                if start <= dt.datetime.strptime(a["exDate"], "%d-%b-%Y").date() <= end]

    def holidays(self):
        return self._holidays

    def index_constituents(self, name):
        if self._constituents is None:
            raise NSEError("offline")
        return self._constituents


# ---- parsing -----------------------------------------------------------------

def test_parse_bhavcopy_strips_spaces_and_dashes():
    rows = [("ADANIPOWER", "EQ", 709.4, 148.2, 175, 146, 170.25, 1000), ("XYZ", "BE", 10, 10, 10, 10, 10, 0)]
    df = parse_bhavcopy(bhav_text(dt.date(2025, 9, 22), rows))
    assert list(df["symbol"]) == ["ADANIPOWER", "XYZ"]
    r = df.iloc[0]
    assert r["date"] == pd.Timestamp("2025-09-22") and r["close"] == 170.25 and r["prev_close"] == 709.4
    assert pd.isna(df.iloc[1]["deliv_pct"])                  # "-" becomes NaN


def test_parse_bhavcopy_rejects_other_formats():
    with pytest.raises(NSEError):
        parse_bhavcopy("A,B\n1,2\n")


@pytest.mark.parametrize("subject,expected", [
    ("Face Value Split (Sub-Division) - From Rs 10/- Per Share To Rs 2/- Per Share", ("split", 5.0)),
    ("Face Value Split (Sub-Division) - From Re 1/- Per Share To Re 0.50/- Per Share", ("split", 2.0)),
    ("Bonus 1:1", ("bonus", 2.0)),
    ("Bonus 3:2", ("bonus", 2.5)),
    ("Consolidation Of Shares From Rs 1/- Per Share To Rs 10/- Per Share", ("consolidation", 0.1)),
    ("Dividend - Rs 7 Per Share", None),
    ("Rights 1:5 @ Premium Rs 100/-", None),
])
def test_parse_action(subject, expected):
    assert parse_action(subject) == expected


def test_parse_actions_keeps_splits_and_bonuses_and_reports_unparsed():
    recs = [{"symbol": "A", "exDate": "22-Sep-2025", "subject": "Face Value Split (Sub-Division) - "
             "From Rs 10/- Per Share To Rs 2/- Per Share"},
            {"symbol": "B", "exDate": "03-Jun-2026", "subject": "Bonus 1:1"},
            {"symbol": "B", "exDate": "03-Jun-2026", "subject": "Bonus 1:1"},          # duplicate
            {"symbol": "C", "exDate": "01-Jan-2026", "subject": "Dividend - Rs 2 Per Share"},
            {"symbol": "D", "exDate": "01-Jan-2026", "subject": "Bonus issue (ratio to be announced)"}]
    ev, unparsed = parse_actions(recs)
    assert list(ev["symbol"]) == ["A", "B"] and list(ev["factor"]) == [5.0, 2.0]
    assert [u["symbol"] for u in unparsed] == ["D"]


def test_apply_adjustments_divides_prices_and_multiplies_volume_before_ex_date():
    df = pd.DataFrame({"date": pd.to_datetime(["2025-09-19", "2025-09-22"]),
                       "open": [700.0, 148.2], "high": [712.0, 175.0], "low": [690.0, 146.0],
                       "close": [709.4, 170.25], "prev_close": [700.0, 709.4],
                       "volume": [100, 600], "deliv_qty": [50, 300]})          # int columns, as stored
    ev = pd.DataFrame({"symbol": ["A"], "ex_date": [dt.date(2025, 9, 22)], "kind": ["split"],
                       "factor": [5.0], "subject": ["x"]})
    out = apply_adjustments(df, ev)
    assert out["close"].tolist() == pytest.approx([141.88, 170.25])
    assert out["prev_close"].iloc[1] == pytest.approx(141.88)      # ex-day prev close adjusted too
    assert out["volume"].tolist() == [500.0, 600.0]
    assert df["close"].iloc[0] == 709.4                            # input untouched


# ---- store -------------------------------------------------------------------

def week_files():
    """Mon 15 .. Fri 19 Sep 2025 with a split on Mon 22; Wed 17 is a 'holiday' with no file."""
    days = [dt.date(2025, 9, d) for d in (15, 16, 18, 19, 22)]
    closes = [700, 705, 708, 709.4, 170.25]
    files = {}
    prev = 695
    for d, c in zip(days, closes, strict=True):
        o = c if d.day != 22 else 148.2
        files[d] = bhav_text(d, [("AAA", "EQ", prev, o, max(o, c) + 1, min(o, c) - 1, c, 1000),
                                 ("BBB", "EQ", 50, 50, 51, 49, 50, 2000)])
        prev = c
    return files


def test_update_downloads_trading_days_and_remembers_closed_days(tmp_path):
    client = FakeClient(week_files())
    store = BhavStore(tmp_path)
    cal = TradingCalendar()
    stats = store.update(client, cal, dt.date(2025, 9, 13), dt.date(2025, 9, 22))
    assert stats["added"] == 5 and stats["no_file"] == 5 and not stats["errors"]
    closed = {dt.date(2025, 9, d) for d in (13, 14, 17, 20, 21)}    # weekends asked once (special sessions)
    assert store.missing() == closed
    assert client.bhav_calls[-4:] == sorted(closed - {dt.date(2025, 9, 17)})   # weekdays first
    assert store.last_date() == dt.date(2025, 9, 22)
    # a second run asks for nothing
    client.bhav_calls.clear()
    assert store.update(client, cal, dt.date(2025, 9, 13), dt.date(2025, 9, 22))["requested"] == 0
    assert client.bhav_calls == []


def test_update_uses_date_inside_file(tmp_path):
    files = week_files()
    files[dt.date(2025, 9, 17)] = files[dt.date(2025, 9, 16)]   # NSE re-serves the 16th's file
    store = BhavStore(tmp_path)
    store.update(FakeClient(files), TradingCalendar(), dt.date(2025, 9, 15), dt.date(2025, 9, 19))
    assert dt.date(2025, 9, 17) not in store.dates()
    assert dt.date(2025, 9, 17) in store.missing()
    assert len(store.read(dt.date(2025, 9, 1), ["AAA"])) == 4


def test_saturday_special_session_is_stored(tmp_path):
    sat = dt.date(2025, 2, 1)                                    # Budget day
    files = {sat: bhav_text(sat, [("AAA", "EQ", 10, 10, 11, 9, 10.5, 100)])}
    store = BhavStore(tmp_path)
    store.update(FakeClient(files), TradingCalendar(), dt.date(2025, 1, 31), dt.date(2025, 2, 3))
    assert sat in store.dates()


def test_today_without_file_is_not_marked_closed(tmp_path):
    store = BhavStore(tmp_path)
    store.update(FakeClient(week_files()), TradingCalendar(), dt.date(2025, 9, 22), dt.date(2025, 9, 23))
    assert dt.date(2025, 9, 23) not in store.missing()          # file may just be late


def test_load_history_adjusts_and_reports_unknown_symbols(tmp_path):
    BhavStore(tmp_path).update(FakeClient(week_files()), TradingCalendar(),
                               dt.date(2025, 9, 15), dt.date(2025, 9, 22))
    split = [{"symbol": "AAA", "exDate": "22-Sep-2025",
              "subject": "Face Value Split (Sub-Division) - From Rs 10/- Per Share To Rs 2/- Per Share"}]
    CorporateActionStore(tmp_path).refresh(FakeClient(actions=split), dt.date(2025, 1, 1),
                                           dt.date(2025, 9, 22))

    data, failed = load_history(["AAA", "BBB", "NOPE"], tmp_path, period="1mo")
    assert failed == ["NOPE"]
    a = data["AAA"]
    assert list(a.columns[:5]) == ["Open", "High", "Low", "Close", "Volume"]
    assert a["Close"].iloc[-2] == pytest.approx(709.4 / 5) and a["Close"].iloc[-1] == 170.25
    assert a["Volume"].iloc[0] == 5000
    assert not check_frame("AAA", a)                            # no jump left after adjustment
    raw, _ = load_history(["AAA"], tmp_path, period="1mo", adjust=False)
    assert [i.check for i in check_frame("AAA", raw["AAA"])] == ["big_jump"]


def test_action_refresh_only_fetches_what_is_new(tmp_path):
    ca, client = CorporateActionStore(tmp_path), FakeClient()
    ca.refresh(client, dt.date(2024, 6, 1), dt.date(2026, 12, 23))
    assert client.action_calls[0][0] == dt.date(2024, 6, 1)
    assert client.action_calls[-1][1] == dt.date(2026, 12, 23) + dt.timedelta(days=90)
    client.action_calls.clear()
    ca.refresh(client, dt.date(2024, 6, 1), dt.date(2026, 12, 24))
    assert min(c[0] for c in client.action_calls) == dt.date(2026, 11, 23)   # last fetch - 30d
    client.action_calls.clear()
    ca.refresh(client, dt.date(2022, 1, 1), dt.date(2026, 12, 24))         # longer period requested
    assert min(c[0] for c in client.action_calls) == dt.date(2022, 1, 1)


def test_period_start():
    end = dt.date(2026, 12, 23)
    assert period_start("2y", end) == dt.date(2024, 12, 22)
    assert period_start("90d", end) == dt.date(2026, 9, 23)
    with pytest.raises(ValueError):
        period_start("two years", end)


# ---- calendar ------------------------------------------------------------------

def test_calendar_skips_weekends_and_holidays():
    cal = TradingCalendar({dt.date(2026, 12, 25)})
    days = cal.trading_days(dt.date(2026, 12, 21), dt.date(2026, 12, 28))
    assert days == [dt.date(2026, 12, d) for d in (21, 22, 23, 24, 28)]


def test_last_completed_session():
    cal = TradingCalendar({dt.date(2026, 12, 25)})

    def at(*a):
        return dt.datetime(*a, tzinfo=IST)
    assert cal.last_completed_session(at(2026, 12, 23, 16, 0)) == dt.date(2026, 12, 23)
    assert cal.last_completed_session(at(2026, 12, 23, 10, 0)) == dt.date(2026, 12, 22)
    assert cal.last_completed_session(at(2026, 12, 27, 12, 0)) == dt.date(2026, 12, 24)   # Sun, Fri holiday


def test_load_calendar_caches_and_survives_offline(tmp_path):
    hol = [dt.date(2026, 1, 26), dt.date(2026, 12, 25)]
    cal = load_calendar(tmp_path, FakeClient(holidays=hol), today=dt.date(2026, 12, 1))
    assert not cal.is_trading_day(dt.date(2026, 1, 26))
    # offline later: the cached list is still used
    class Down(FakeClient):
        def holidays(self):
            raise NSEError("blocked")
    cal = load_calendar(tmp_path, Down(), today=dt.date(2026, 12, 23))
    assert not cal.is_trading_day(dt.date(2026, 12, 25))
    assert load_calendar(tmp_path / "empty").holidays == set()


# ---- quality -------------------------------------------------------------------

def test_quality_flags_bad_bars_gaps_and_stale_symbols():
    idx = pd.bdate_range("2026-01-01", periods=20)
    df = pd.DataFrame({"Open": 100.0, "High": 101.0, "Low": 99.0, "Close": 100.0, "Volume": 1e5}, index=idx)
    df.iloc[3, df.columns.get_loc("High")] = 98.0                    # high below close
    df.iloc[8:, df.columns.get_loc("Close")] = 160.0                 # +60% jump
    df.iloc[8:, df.columns.get_loc("High")] = 161.0
    df.iloc[8:, df.columns.get_loc("Open")] = 160.0
    df.iloc[5, df.columns.get_loc("Volume")] = 0
    short = df.drop(idx[10]).iloc[:-6]                                # a hole, and 6 days behind
    checks = {i.check for i in check_frame("X", short, idx)}
    assert checks == {"ohlc_inconsistent", "big_jump", "zero_volume", "missing_days", "stale"}


# ---- universe & config ---------------------------------------------------------

def test_universe_downloads_caches_and_falls_back(tmp_path):
    assert load_universe("nifty200", tmp_path, FakeClient(constituents=["A", "B"])) == ["A", "B"]
    assert load_universe("nifty200", tmp_path, FakeClient()) == ["A", "B"]          # from cache
    assert load_universe("nifty50", tmp_path / "x", FakeClient()) == NIFTY50        # bundled fallback
    with pytest.raises(RuntimeError):
        load_universe("midcap150", tmp_path / "y", FakeClient())
    with pytest.raises(ValueError):
        load_universe("dow30", tmp_path, FakeClient())


def test_config_data_source(tmp_path):
    p = tmp_path / "c.yaml"
    p.write_text("data_source: yahoo\n")
    assert load_config(p).data_source == "yahoo"
    p.write_text("data_source: bloomberg\n")
    with pytest.raises(ConfigError):
        load_config(p)


def test_cli_data_info_and_check_on_empty_store(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    assert cli.main(["data", "info"]) == 0
    assert "No NSE data" in capsys.readouterr().out
    assert cli.main(["data", "check", "--symbols", "AAA"]) == 1


def _response(body: bytes, ctype: str = "text/html"):
    import requests
    r = requests.Response()
    r.status_code, r._content = 200, body
    r.headers["Content-Type"] = ctype
    return r


def test_api_non_json_reply_is_retried_then_raised(monkeypatch):
    import requests

    from stockscanner.data import nse
    monkeypatch.setattr(nse.time, "sleep", lambda s: None)
    replies = [_response(b"\n<html>Access Denied</html>")] * 4
    calls: list[str] = []

    def get(url, **kw):
        calls.append(url)
        return replies.pop(0) if url != nse.SITE else _response(b"home")
    session = requests.Session()
    monkeypatch.setattr(session, "get", get)
    client = nse.NSEClient(delay=0, retries=2, session=session)
    with pytest.raises(NSEError, match=r"expected JSON.*Access Denied"):
        client.corporate_actions(dt.date(2026, 1, 1), dt.date(2026, 2, 1))
    assert calls.count(nse.SITE) == 2            # cookies refreshed before each retry
    replies[:] = [_response(b"<html></html>"), _response(b'{"CM": []}', "application/json")]
    assert client.holidays() == []                # recovers on the retry


def test_update_nse_survives_bad_corporate_actions_reply(tmp_path):
    from stockscanner.data.sources import update_nse
    day = dt.date(2026, 12, 23)

    class BadActions(FakeClient):
        def corporate_actions(self, start, end):
            raise ValueError("Expecting value: line 2 column 1 (char 1)")
    client = BadActions(files={day: bhav_text(day, [("AAA", "EQ", 100, 100, 101, 99, 100, 1000)])})
    now = dt.datetime(2026, 12, 23, 18, 0, tzinfo=IST)
    stats = update_nse(tmp_path, "1mo", client=client, now=now)
    assert stats["added"] >= 1 and stats["end"] == day
    assert "Expecting value" in stats["actions_error"] and stats["action_events"] == 0
