import datetime as dt
import json

import numpy as np
import pandas as pd
import yaml

from stockscanner import cli, daily


def frame(last_volume=2.5e6, end="2026-12-23", n=80):
    close = np.concatenate([np.full(n - 1, 100.0), [103.0]])
    idx = pd.bdate_range(end=end, periods=n)
    return pd.DataFrame({"Open": close, "High": close * 1.01, "Low": close * 0.99, "Close": close,
                         "Volume": np.r_[np.full(n - 1, 1e6), last_volume], "DelivPct": 40.0}, index=idx)


def fake_env(monkeypatch, data, end=dt.date(2026, 12, 23)):
    calls = {"update": 0}

    def update(*a, **k):
        calls["update"] += 1
        return {"end": end, "errors": [], "actions_error": None}
    monkeypatch.setattr(daily, "update_nse", update)
    monkeypatch.setattr(daily, "load_universe", lambda name, cache: [*data, "GONE"])
    monkeypatch.setattr(daily, "load_history", lambda syms, cache, period: (data, ["GONE"]))
    return calls


def test_report_contents(monkeypatch, tmp_path):
    data = {"AAA": frame(), "BBB": frame(last_volume=1e6), "OLD": frame(end="2026-12-10")}
    fake_env(monkeypatch, data)
    rep = daily.run_daily(tmp_path, tmp_path / "out", "nifty500", ["volume_spike", "nr7"], log=lambda m: None)
    assert rep["as_of"] == "2026-12-23" and rep["stale"] is False and rep["schema"] == daily.SCHEMA
    assert rep["scanned"] == 2 and rep["not_current"] == ["OLD"] and rep["missing_symbols"] == ["GONE"]
    spikes = [m for m in rep["matches"] if m["scan"] == "volume_spike"]
    assert [m["symbol"] for m in spikes] == ["AAA"]
    m = spikes[0]
    assert m["close"] == 103.0 and round(m["change_pct"], 2) == 3.0 and m["volume_ratio"] == 2.5
    assert m["deliv_pct"] == 40.0 and m["details"]["vol_ratio"] == 2.5
    assert rep["scans"]["volume_spike"]["count"] == 1


def test_outputs_written_and_valid_json(monkeypatch, tmp_path):
    fake_env(monkeypatch, {"AAA": frame()})
    out = tmp_path / "out"
    daily.run_daily(tmp_path, out, "nifty50", ["volume_spike"], log=lambda m: None)
    latest = json.loads((out / "results" / "latest.json").read_text())
    assert json.loads((out / "results" / "2026" / "2026-12-23.json").read_text()) == latest
    assert json.loads((out / "results" / "index.json").read_text()) == {"dates": ["2026-12-23"]}
    assert "AAA" in (out / "results" / "latest.csv").read_text()
    assert "volume_spike" in (out / "summary.md").read_text()
    assert (out / "README.md").exists() and (out / "quality" / "latest.json").exists()


def test_stale_flag_and_skip_if_current(monkeypatch, tmp_path):
    out = tmp_path / "out"
    fake_env(monkeypatch, {"AAA": frame(end="2026-12-22")}, end=dt.date(2026, 12, 23))
    assert daily.run_daily(tmp_path, out, "nifty50", ["nr7"], log=lambda m: None)["stale"] is True

    fake_env(monkeypatch, {"AAA": frame()})
    first = daily.run_daily(tmp_path, out, "nifty50", ["nr7"], skip_if_current=True, log=lambda m: None)
    assert first["stale"] is False and "skipped" not in first
    before = (out / "results" / "latest.json").read_text()
    again = daily.run_daily(tmp_path, out, "nifty50", ["nr7"], skip_if_current=True, log=lambda m: None)
    assert again["skipped"] is True and (out / "results" / "latest.json").read_text() == before
    other = daily.run_daily(tmp_path, out, "nifty200", ["nr7"], skip_if_current=True, log=lambda m: None)
    assert "skipped" not in other                                 # a different universe is rewritten


def test_old_daily_files_are_pruned(monkeypatch, tmp_path):
    old = tmp_path / "out" / "results" / "2024" / "2024-01-02.json"
    old.parent.mkdir(parents=True)
    old.write_text("{}")
    fake_env(monkeypatch, {"AAA": frame()})
    daily.run_daily(tmp_path, tmp_path / "out", "nifty50", ["nr7"], log=lambda m: None)
    assert not old.exists()


def test_cli_daily(monkeypatch, tmp_path):
    fake_env(monkeypatch, {"AAA": frame()})
    monkeypatch.chdir(tmp_path)
    assert cli.main(["daily", "--out", "o", "--scans", "volume_spike"]) == 0
    assert cli.main(["daily", "--out", "o", "--source", "yahoo"]) == 2
    assert cli.main(["daily", "--out", "o", "--scans", "bogus"]) == 2


def test_cli_daily_warnings_are_single_unwrapped_lines_in_actions(monkeypatch, tmp_path, capsys):
    fake_env(monkeypatch, {"AAA": frame()})
    reason = "x" * 150 + " 100% blocked\nsecond line"
    monkeypatch.setattr(daily, "update_nse", lambda *a, **k: {
        "end": dt.date(2026, 12, 23), "errors": [], "actions_error": reason, "action_events": 0})
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.chdir(tmp_path)
    assert cli.main(["daily", "--out", "o", "--scans", "nr7"]) == 0
    warn = [ln for ln in capsys.readouterr().out.splitlines() if "not refreshed" in ln]
    expected = "::warning::corporate actions not refreshed: " + "x" * 150 + " 100%25 blocked%0Asecond line"
    assert warn == [expected]


def test_workflow_is_valid_yaml():
    from pathlib import Path
    wf = yaml.safe_load((Path(__file__).parents[1] / ".github/workflows/daily.yml").read_text())
    steps = wf["jobs"]["scan"]["steps"]
    assert any("stockscanner daily" in s.get("run", "") for s in steps)
    assert wf["permissions"] == {"contents": "write"}


def test_missing_adjustments_warn_and_get_republished(monkeypatch, tmp_path):
    out = tmp_path / "out"
    fake_env(monkeypatch, {"AAA": frame()})
    monkeypatch.setattr(daily, "update_nse", lambda *a, **k: {
        "end": dt.date(2026, 12, 23), "errors": [], "actions_error": "blocked", "action_events": 0})
    logs: list[str] = []
    rep = daily.run_daily(tmp_path, out, "nifty50", ["nr7"], skip_if_current=True, log=logs.append)
    assert "NOT adjusted" in rep["warnings"][0]
    assert "NOT adjusted" in (out / "summary.md").read_text(encoding="utf-8")
    assert any("blocked" in m for m in logs)
    # the next run gets the corporate actions: same session, but it must not be skipped
    fake_env(monkeypatch, {"AAA": frame()})
    again = daily.run_daily(tmp_path, out, "nifty50", ["nr7"], skip_if_current=True, log=lambda m: None)
    assert "skipped" not in again and again["warnings"] == []
