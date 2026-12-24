"""User configuration (YAML).

Lookup order: the path given with --config, else ./stockscanner.yaml if present,
else built-in defaults. Scan parameters are validated against each scan's
function signature, so a misspelled scan or parameter name is an error rather
than being silently ignored.
"""
from __future__ import annotations

import inspect
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from .scans import REGISTRY

DEFAULT_FILE = "stockscanner.yaml"


class ConfigError(ValueError):
    pass


@dataclass
class Config:
    universe: str = "nifty50"
    period: str = "2y"
    backtest_period: str = "5y"
    cache_dir: Path = Path("cache")
    cost_bps: float = 20.0
    scans: list[str] | None = None            # None = every registered scan
    scan_params: dict[str, dict[str, Any]] = field(default_factory=dict)
    data_source: str = "nse"                  # nse | yahoo
    source: str = "defaults"                  # where this config was read from


def scan_defaults(name: str) -> dict[str, Any]:
    """Parameters (and default values) a scan accepts, excluding the data frame."""
    sig = inspect.signature(REGISTRY[name].fn)
    return {k: p.default for k, p in list(sig.parameters.items())[1:]
            if p.default is not inspect.Parameter.empty}


def _validate_params(params: dict) -> dict[str, dict[str, Any]]:
    if not isinstance(params, dict):
        raise ConfigError("'scan_params' must be a mapping of scan name -> parameters")
    out: dict[str, dict[str, Any]] = {}
    for name, kw in params.items():
        if name not in REGISTRY:
            raise ConfigError(f"scan_params: unknown scan '{name}'")
        kw = kw or {}
        if not isinstance(kw, dict):
            raise ConfigError(f"scan_params.{name} must be a mapping")
        allowed = scan_defaults(name)
        bad = [k for k in kw if k not in allowed]
        if bad:
            raise ConfigError(f"scan_params.{name}: unknown parameter(s) {bad}; "
                              f"allowed: {sorted(allowed)}")
        out[name] = {k: (tuple(v) if isinstance(v, list) else v) for k, v in kw.items()}
    return out


def load_config(path: str | Path | None = None) -> Config:
    if path is None:
        if not Path(DEFAULT_FILE).exists():
            return Config()
        path = DEFAULT_FILE
    p = Path(path)
    if not p.exists():
        raise ConfigError(f"config file not found: {p}")
    raw = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    if not isinstance(raw, dict):
        raise ConfigError(f"{p}: top level must be a mapping")
    known = {"universe", "period", "backtest_period", "cache_dir", "cost_bps", "scans", "scan_params",
             "data_source"}
    unknown = sorted(set(raw) - known)
    if unknown:
        raise ConfigError(f"{p}: unknown key(s) {unknown}; allowed: {sorted(known)}")
    scans = raw.get("scans")
    if scans is not None:
        if not isinstance(scans, list) or not all(isinstance(s, str) for s in scans):
            raise ConfigError("'scans' must be a list of scan names")
        missing = [s for s in scans if s not in REGISTRY]
        if missing:
            raise ConfigError(f"'scans': unknown scan(s) {missing}")
    data_source = str(raw.get("data_source", Config.data_source)).lower()
    if data_source not in ("nse", "yahoo"):
        raise ConfigError(f"'data_source' must be nse or yahoo, not '{data_source}'")
    cfg = Config(
        data_source=data_source,
        universe=str(raw.get("universe", Config.universe)),
        period=str(raw.get("period", Config.period)),
        backtest_period=str(raw.get("backtest_period", Config.backtest_period)),
        cache_dir=Path(raw.get("cache_dir", "cache")),
        cost_bps=float(raw.get("cost_bps", Config.cost_bps)),
        scans=scans,
        scan_params=_validate_params(raw.get("scan_params") or {}),
        source=str(p),
    )
    return cfg


def default_config_yaml() -> str:
    """A complete, commented config listing every scan and its default parameters."""
    lines = [
        "# stockscanner configuration. Remove anything you don't want to change;",
        "# missing values fall back to the built-in defaults.",
        "data_source: nse         # nse (official bhavcopy, adjusted locally) | yahoo",
        "universe: nifty50        # nifty50 | nifty200 | nifty500 | midcap150 | all ... (see --help)",
        "period: 2y               # history downloaded for `scan`",
        "backtest_period: 5y      # history downloaded for `backtest`",
        "cache_dir: cache",
        "cost_bps: 20             # round-trip trading cost used by the backtest",
        "# scans: [breakout52w, volume_spike]   # uncomment to limit the default scan set",
        "scan_params:",
    ]
    for name in REGISTRY:
        params = scan_defaults(name)
        if not params:
            continue
        lines.append(f"  {name}:")
        for k, v in params.items():
            if isinstance(v, tuple):
                v = list(v)
            dumped = yaml.safe_dump(v, default_flow_style=True).strip().removesuffix("...").strip()
            lines.append(f"    {k}: {dumped}")
    return "\n".join(lines) + "\n"
