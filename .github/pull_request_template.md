## What does this change?

<!-- One or two sentences. Link the issue if there is one. -->

## Checklist

- [ ] `ruff check .`, `mypy stockscanner` and `pytest` pass locally
- [ ] Tests added or updated
- [ ] `CHANGELOG.md` updated under "Unreleased"

### For new or changed scans

- [ ] Uses only data up to the last bar (no look-ahead)
- [ ] Thresholds are scale-free and exposed as keyword arguments
- [ ] Source of the rule linked in the docstring (if any)
- [ ] Backtest pasted below (`stockscanner backtest --scans <name> --horizon 10`)

```
<backtest output>
```
