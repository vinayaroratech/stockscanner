"""Dashboard data, Telegram alerts and the release/pages workflows."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest
import requests
import yaml

from stockscanner import alerts, cli
from stockscanner.alerts import AlertError, format_alert, send_telegram
from stockscanner.scans import REGISTRY

ROOT = Path(__file__).parents[1]


def report(n_syms=3, warnings=None, scans=("volume_spike", "nr7", "breakout52w")):
    matches = [{"symbol": f"S{i}", "scan": s, "close": 10.0, "change_pct": 1.0, "volume": 1e5,
                "volume_ratio": 2.0, "deliv_pct": 40.0, "details": {}}
               for s in scans[:2] for i in range(n_syms)]
    matches.append({"symbol": "M&M", "scan": "volume_spike", "close": 1.0, "change_pct": 0.0,
                    "volume": 1.0, "volume_ratio": 1.0, "deliv_pct": 1.0, "details": {}})
    return {"universe": "nifty50", "as_of": "2026-12-24", "expected_session": "2026-12-24",
            "stale": False, "warnings": warnings or [], "scanned": 50, "matches": matches,
            "scans": {s: {"description": s, "category": "x", "count": 0} for s in scans}}


def test_every_scan_has_a_category():
    cats = {s.category for s in REGISTRY.values()}
    assert cats == {"breakout", "candles", "momentum", "patterns", "trend", "volume"}


def test_alert_lists_scans_with_matches_and_escapes_html():
    (msg,) = format_alert(report(warnings=["prices <unadjusted>"]), dashboard_url="https://x.io/?a=1&b=2")
    assert "<b>stockscanner · nifty50 · Thu 24 Dec 2026</b>" in msg
    assert "M&amp;M" in msg and "M&M" not in msg
    assert "⚠️ prices &lt;unadjusted&gt;" in msg
    assert "<b>volume_spike</b> (4)" in msg and "<b>nr7</b> (3)" in msg
    assert "breakout52w" not in msg                       # no matches, so not listed
    assert 'href="https://x.io/?a=1&amp;b=2"' in msg
    assert "S0 (2)" in msg                                # matched two scans


def test_alert_scan_filter_and_top():
    (msg,) = format_alert(report(n_syms=15), scans=["nr7"], top=5)
    assert "volume_spike" not in msg
    assert "<b>nr7</b> (15): S0, S1, S10, S11, S12 +10" in msg
    (none,) = format_alert(report(), scans=["breakout52w"])
    assert "No matches for the selected scans today." in none


def test_long_alerts_are_split_under_the_limit():
    scans = tuple(f"scan{i:02d}" for i in range(60))
    rep = report(scans=scans)
    rep["matches"] = [{"symbol": f"SYMBOL{j:03d}", "scan": s} for s in scans for j in range(20)]
    msgs = format_alert(rep, top=20)
    assert len(msgs) > 1 and all(len(m) <= alerts.LIMIT for m in msgs)
    joined = "\n".join(msgs)
    assert all(f"<b>{s}</b>" in joined for s in scans)


class FakeSession:
    def __init__(self, replies):
        self.replies, self.posts = list(replies), []

    def post(self, url, json=None, timeout=None):
        self.posts.append((url, json))
        r = self.replies.pop(0)
        if isinstance(r, Exception):
            raise r
        resp = requests.Response()
        resp.status_code, resp._content = r[0], r[1].encode()
        return resp


def test_send_telegram_retries_and_hides_the_token(monkeypatch):
    monkeypatch.setattr(alerts.time, "sleep", lambda s: None)
    s = FakeSession([(429, '{"parameters": {"retry_after": 1}}'), (200, "{}"), (200, "{}")])
    send_telegram("SECRET", "42", ["a", "b"], session=s)
    assert [p[1]["text"] for p in s.posts] == ["a", "a", "b"]
    assert s.posts[0][1]["parse_mode"] == "HTML" and s.posts[0][1]["chat_id"] == "42"

    bad = FakeSession([(400, '{"description": "Bad Request: chat not found"}')])
    with pytest.raises(AlertError, match="chat not found") as e:
        send_telegram("SECRET", "42", ["a"], session=bad)
    assert "SECRET" not in str(e.value)

    down = FakeSession([requests.ConnectionError("https://api.telegram.org/botSECRET/x")] * 3)
    with pytest.raises(AlertError) as e:
        send_telegram("SECRET", "42", ["a"], session=down)
    assert "SECRET" not in str(e.value)

    with pytest.raises(AlertError, match="must both be set"):
        send_telegram("", "42", ["a"])


def test_cli_alert(monkeypatch, tmp_path, capsys):
    path = tmp_path / "latest.json"
    path.write_text(json.dumps(report()), encoding="utf-8")
    assert cli.main(["alert", "--results", str(path), "--dry-run"]) == 0
    assert "<b>volume_spike</b>" in capsys.readouterr().out
    assert cli.main(["alert", "--results", str(path), "--scans", "bogus", "--dry-run"]) == 2
    assert cli.main(["alert", "--results", str(tmp_path / "missing.json")]) == 1

    sent = {}
    monkeypatch.setattr(alerts, "send_telegram", lambda t, c, m: sent.update(token=t, chat=c, n=len(m)))
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "T")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "C")
    assert cli.main(["alert", "--results", str(path)]) == 0
    assert sent == {"token": "T", "chat": "C", "n": 1}


def workflow(name):
    return yaml.safe_load((ROOT / ".github/workflows" / name).read_text(encoding="utf-8"))


def test_daily_workflow_alerts_only_on_a_new_session():
    steps = {s.get("name"): s for s in workflow("daily.yml")["jobs"]["scan"]["steps"]}
    alert = steps["Send the Telegram alert"]
    assert "steps.publish.outputs.as_of != steps.previous.outputs.as_of" in alert["if"]
    assert alert["continue-on-error"] is True
    assert "secrets.TELEGRAM_BOT_TOKEN" in alert["env"]["TELEGRAM_BOT_TOKEN"]
    assert steps["Publish results to the data branch"]["id"] == "publish"
    assert steps["Get the published results"]["id"] == "previous"


def test_pages_workflow_bundles_dashboard_and_results():
    wf = workflow("pages.yml")
    assert wf["permissions"] == {"contents": "read", "pages": "write", "id-token": "write"}
    run = " ".join(s.get("run", "") for s in wf["jobs"]["deploy"]["steps"])
    assert "cp -r dashboard/." in run and "results quality" in run
    for f in ("index.html", "app.js", "style.css"):
        assert (ROOT / "dashboard" / f).exists()


def test_release_workflow_uses_trusted_publishing():
    wf = workflow("release.yml")
    jobs = wf["jobs"]
    assert wf[True]["push"]["tags"] == ["v*"]              # yaml reads `on` as True
    assert jobs["pypi"]["permissions"] == {"id-token": "write"}
    assert jobs["pypi"]["environment"]["name"] == "pypi"
    assert not any("password" in json.dumps(s) for s in jobs["pypi"]["steps"])


@pytest.mark.skipif(shutil.which("awk") is None, reason="awk not available")
def test_release_notes_extraction(tmp_path):
    jobs = workflow("release.yml")["jobs"]
    step = next(s for s in jobs["github-release"]["steps"] if "awk" in s.get("run", ""))
    (tmp_path / "notes.awk").write_text(
        re.search(r"awk -v v=\"\$version\" '(.+?)' CHANGELOG.md", step["run"]).group(1), encoding="utf-8")
    (tmp_path / "CHANGELOG.md").write_text(
        "# Changelog\n\n## [Unreleased]\n\n- u\n\n## [0.2.0] - 2027-01-01\n\n### Added\n\n- x\n\n"
        "## [0.2.01] - 2027-01-02\n\n- not this\n", encoding="utf-8")
    out = subprocess.run(["awk", "-v", "v=0.2.0", "-f", "notes.awk", "CHANGELOG.md"], cwd=tmp_path,
                         capture_output=True, text=True).stdout
    assert out.strip() == "### Added\n\n- x"
