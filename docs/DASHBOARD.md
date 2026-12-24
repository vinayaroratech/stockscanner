# Using the dashboard

**https://vinayaroratech.github.io/stockscanner/**

The dashboard shows the latest evening's scan results for the Nifty 500. It updates
by itself after each daily run, which starts at 19:17 IST (GitHub sometimes starts
scheduled runs up to half an hour late). It is
for research, not a list of recommendations; see the [disclaimer](../DISCLAIMER.md).

## The page

**Header.** The session picker lists every trading day of the last year. The **‹** and
**›** buttons beside it step to the previous and next trading session; the **←** and
**→** keys do the same (except while typing in the search box). Hover over a button to
see which date it goes to. **‹** is greyed out on the oldest available session and **›** on the
latest. Your filters stay as they are when you change day, so you can follow a scan or a
stock from one session to the next.

A banner appears when you view an earlier session, with a **Back to latest** button,
when the latest data is stale, or when the day's results carry a data warning.

**Summary cards.** The session and universe, stocks scanned, stocks matching the
current filters, how many scans found anything, and when the results were generated
(IST).

**Stocks tab** (the default) has one row per stock that matched at least one scan.

| Column | Meaning |
|---|---|
| Close | Closing price for the session, adjusted for splits and bonuses |
| Change | Change from the previous close |
| Vol × | Volume divided by the average of the previous 20 sessions. 3.0 means three times normal volume |
| Deliv % | Share of traded quantity taken for delivery (NSE data). High delivery on a big move suggests conviction rather than intraday trading |
| Scans | How many scans the stock matched |
| Matched | The scans, as chips |

- **Click a column heading** to sort; click again to reverse. The default sort is by
  number of scans matched.
- **Click a row** to open it: one card per matched scan with the numbers behind the
  match (for example the prior 52-week high and how far below it the stock is), plus
  links to the chart on TradingView and the quote on NSE.
- **Click a scan chip** to keep only stocks that match that scan. Click more chips to
  narrow it further: the table shows stocks that match **all** selected scans, for
  example `volume_spike` + `breakout52w`. Click a selected chip again, or **Clear**, to
  remove it.

**Scans tab.** Every scan grouped by category (breakout, candles, momentum, patterns,
trend, volume), with its description and number of matches. Scans with no matches are
greyed out. Click a scan to see its stocks.

**Filters.**
- **Search** finds symbols containing the text.
- **Category** keeps only scans from one group; the scan counts per stock follow.
- **At least N scans** hides stocks that matched fewer scans: a quick way to find stocks
  where several signals line up.

**Download CSV** saves the table exactly as filtered, one row per stock.

**Data quality** (at the bottom, when there are issues) lists checks that failed, such
as an unexplained price jump from a demerger. Treat scan results for those stocks with
care.

## Sharing a view

Filters are kept in the address bar, so you can bookmark or share a filtered view:

| Part of the URL | Meaning |
|---|---|
| `#scans=volume_spike,breakout52w` | Stocks matching all of these scans |
| `#q=TATA` | Symbol search |
| `#cat=momentum` | Category |
| `#min=3` | At least 3 scans |
| `#view=scans` | Open on the Scans tab |
| `#date=2026-12-23` | A past session |

They combine, for example
`https://vinayaroratech.github.io/stockscanner/#scans=volume_spike&min=2`.

## Using the data directly

The same files the dashboard reads are public, for spreadsheets or your own code:

| URL | Contents |
|---|---|
| `https://vinayaroratech.github.io/stockscanner/results/latest.json` | The latest results: one entry per (stock, scan) match, plus scan descriptions, counts and warnings |
| `https://vinayaroratech.github.io/stockscanner/results/latest.csv` | The matches as a flat table (opens in Excel or Google Sheets) |
| `https://vinayaroratech.github.io/stockscanner/results/index.json` | The list of available sessions |
| `https://vinayaroratech.github.io/stockscanner/results/YYYY/YYYY-MM-DD.json` | One session's results |
| `https://vinayaroratech.github.io/stockscanner/quality/latest.json` | Data quality issues |

The same files are also on the repository's
[`data` branch](https://github.com/vinayaroratech/stockscanner/tree/data). In Google
Sheets, `=IMPORTDATA("https://vinayaroratech.github.io/stockscanner/results/latest.csv")`
pulls the latest matches into a sheet.

Each JSON file carries a `schema` number; fields may be added in future, but existing
ones keep their meaning unless the number changes.

## Your own dashboard

A fork gets its own dashboard at `https://<your-username>.github.io/stockscanner/`
with your universe and settings; see [SETUP.md](SETUP.md#run-your-own-copy-fork).
To try changes to the page locally:

```bash
stockscanner daily --out site --no-update     # results from your local data
cp dashboard/* site/
python -m http.server --directory site        # then open http://localhost:8000
```

Adding `?data=<url>` to the page address makes it read results from another location,
for example `?data=https://raw.githubusercontent.com/vinayaroratech/stockscanner/data`.
