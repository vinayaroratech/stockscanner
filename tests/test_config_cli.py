import numpy as np
import pandas as pd
import pytest
import yaml

from stockscanner import __version__, cli
from stockscanner.config import ConfigError, default_config_yaml, load_config, scan_defaults


def write(tmp_path, text):
    p = tmp_path / "cfg.yaml"
    p.write_text(text, encoding="utf-8")
    return p


def test_defaults_when_no_file(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    cfg = load_config()
    assert cfg.universe == "nifty50" and cfg.scan_params == {} and cfg.source == "defaults"


def test_valid_config_is_loaded(tmp_path):
    p = write(tmp_path, "universe: nifty500\ncost_bps: 15\nscans: [nr7, volume_spike]\n"
                        "scan_params:\n  volume_spike: {ratio: 3}\n  ma_reversal: {lengths: [20, 50]}\n")
    cfg = load_config(p)
    assert cfg.universe == "nifty500" and cfg.cost_bps == 15
    assert cfg.scans == ["nr7", "volume_spike"]
    assert cfg.scan_params["volume_spike"] == {"ratio": 3}
    assert cfg.scan_params["ma_reversal"] == {"lengths": (20, 50)}


@pytest.mark.parametrize("text, msg", [
    ("scan_params:\n  no_such_scan: {x: 1}\n", "unknown scan"),
    ("scan_params:\n  volume_spike: {ratoi: 3}\n", "unknown parameter"),
    ("scans: [nr7, bogus]\n", "unknown scan"),
    ("univrse: nifty50\n", "unknown key"),
    ("- just\n- a list\n", "mapping"),
])
def test_invalid_config_is_rejected(tmp_path, text, msg):
    with pytest.raises(ConfigError, match=msg):
        load_config(write(tmp_path, text))


def test_missing_config_file_is_an_error(tmp_path):
    with pytest.raises(ConfigError, match="not found"):
        load_config(tmp_path / "nope.yaml")


def test_generated_default_config_round_trips(tmp_path):
    p = write(tmp_path, default_config_yaml())
    cfg = load_config(p)
    assert cfg.scan_params["volume_spike"] == {"ratio": 2.0}
    assert cfg.scan_params["ma_reversal"]["lengths"] == (20, 50, 200)
    for name, params in cfg.scan_params.items():
        assert params == {k: v for k, v in scan_defaults(name).items()}


def test_config_params_reach_the_scan(monkeypatch, tmp_path, capsys):
    close = np.concatenate([np.full(79, 100.0), [103.0]])
    idx = pd.bdate_range(end="2026-12-22", periods=80)
    df = pd.DataFrame({"Open": close, "High": close * 1.01, "Low": close * 0.99, "Close": close,
                       "Volume": np.r_[np.full(79, 1e6), 2.5e6]}, index=idx)
    monkeypatch.setattr(cli, "fetch_history", lambda *a, **k: ({"AAA": df}, []))
    monkeypatch.chdir(tmp_path)
    assert cli.main(["scan", "--symbols", "AAA", "--scans", "volume_spike"]) == 0
    assert "AAA" in capsys.readouterr().out                       # ratio 2.5 >= default 2.0
    (tmp_path / "stockscanner.yaml").write_text("scan_params:\n  volume_spike: {ratio: 3}\n")
    assert cli.main(["scan", "--symbols", "AAA", "--scans", "volume_spike"]) == 0
    assert "0 result(s)" in capsys.readouterr().out               # 2.5 < 3 from the config file


def test_cli_rejects_unknown_scan_and_bad_config(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert cli.main(["scan", "--symbols", "AAA", "--scans", "bogus"]) == 2
    (tmp_path / "bad.yaml").write_text("scan_params:\n  nr7: {x: 1}\n")
    assert cli.main(["--config", "bad.yaml", "scan", "--symbols", "AAA"]) == 2


def test_init_config_and_version(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    assert cli.main(["init-config"]) == 0
    assert yaml.safe_load((tmp_path / "stockscanner.yaml").read_text())["universe"] == "nifty50"
    assert cli.main(["init-config"]) == 1                         # refuses to overwrite
    assert cli.main(["init-config", "--force"]) == 0
    with pytest.raises(SystemExit):
        cli.main(["--version"])
    assert __version__ in capsys.readouterr().out
