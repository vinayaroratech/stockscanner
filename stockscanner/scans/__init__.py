"""Scan registry. Importing this package registers every built-in scan."""
from . import breakout, candles, momentum, patterns, trend, volume  # noqa: F401
from .base import REGISTRY, Scan, get_scans, scan  # noqa: F401
