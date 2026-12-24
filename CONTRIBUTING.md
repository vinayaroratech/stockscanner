# Contributing to stockscanner

Thanks for helping. This project values **correctness and honesty over feature count**.
A scan that has been tested and backtested beats three that haven't been.

## Development setup

```bash
git clone https://github.com/vinayaroratech/stockscanner.git && cd stockscanner
python -m venv .venv
# Windows: .venv\Scripts\activate    macOS/Linux: source .venv/bin/activate
pip install -e ".[dev]"
pre-commit install --hook-type pre-commit --hook-type pre-push
```

Before opening a pull request, run:

```bash
ruff check .
mypy stockscanner
pytest --cov
```

CI runs the same checks on Linux and Windows across the supported Python versions.

## Adding or changing a scan

A scan pull request needs:

1. **The scan**: one function in `stockscanner/scans/`, registered with `@scan(name, description)`.
   - Data is daily OHLCV, **oldest first**; the last row is the latest completed bar.
   - Never look past the last row. The backtest relies on this.
   - Thresholds must be scale-free (percentages or ratios, not rupees), and they must be
     keyword arguments with defaults so the config file can tune them.
   - Return `None` for no match, or a small dict of the values behind the match.
2. **Tests** in `tests/`: at least one input that matches and one that doesn't. Every scan is
   also run automatically on random and flat data to catch crashes.
3. **A backtest result** pasted into the pull request:
   `stockscanner backtest --scans your_scan --horizon 10`.
   A scan with no edge can still be merged (for example as a filter), but the numbers must be shown.
4. **The source**, if the rule comes from somewhere (a book, PKScreener, Chartink), linked in the docstring.

## Code style

- `ruff` handles linting and import order, and `mypy` handles type checks. Both run in CI.
- Prefer readable, explicit trading rules to clever vectorisation.
- Don't add new dependencies without discussing them in an issue first.

## Releasing (maintainers)

1. Set `__version__` in `stockscanner/__init__.py` and rename the changelog's
   `[Unreleased]` section to `[X.Y.Z] - YYYY-MM-DD`.
2. Commit, then tag and push: `git tag vX.Y.Z && git push origin main vX.Y.Z`.
3. [`release.yml`](.github/workflows/release.yml) checks that the tag, version and
   changelog agree, builds and smoke-tests the package, publishes it to PyPI with trusted
   publishing (no token is stored) and creates the GitHub release from the changelog.

## Reporting bugs

Open an issue using the bug template. For a wrong scan result, include the symbol, the date,
and what you expected. For security problems, see [SECURITY.md](SECURITY.md).

## Code of conduct

Participation is governed by our [Code of Conduct](CODE_OF_CONDUCT.md).
