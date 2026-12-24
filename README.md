# stockscanner data

Written by the daily GitHub Actions job of
[stockscanner](https://github.com/vinayaroratech/stockscanner). This branch is replaced
by a single fresh commit every day, so it carries no history.

| Path | Contents |
|---|---|
| `results/latest.json` | Newest scan results (schema documented in `stockscanner/daily.py`) |
| `results/latest.csv` | The same matches as a flat table |
| `results/YYYY/YYYY-MM-DD.json` | Results for each trading day of the last year |
| `quality/latest.json` | Data quality issues |

Results are computed from NSE's official end-of-day data, adjusted for splits and
bonuses. The raw price files are not republished here. Not investment advice.
