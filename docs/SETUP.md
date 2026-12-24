# Setup guide

Everything you can configure for the hosted pipeline: the daily scan, the dashboard,
Telegram alerts and PyPI releases. For the command-line tool on your own computer, the
[README](../README.md#quick-start) is enough.

- [What runs where](#what-runs-where)
- [Settings reference](#settings-reference)
- [Run your own copy (fork)](#run-your-own-copy-fork)
- [Telegram alerts](#telegram-alerts)
- [PyPI releases (maintainers)](#pypi-releases-maintainers)
- [Troubleshooting](#troubleshooting)

## What runs where

| Workflow | When | What it does |
|---|---|---|
| [Daily scan](../.github/workflows/daily.yml) | 19:17 IST and 22:47 IST every day, or by hand | Downloads NSE data, runs every scan, publishes results to the `data` branch, sends the Telegram alert |
| [Dashboard](../.github/workflows/pages.yml) | After each successful daily scan, when `dashboard/` changes, or by hand | Deploys the dashboard with the latest results to GitHub Pages |
| [CI](../.github/workflows/ci.yml) | Every push and pull request | Lint, type checks, tests on Linux and Windows, package build |
| [Release](../.github/workflows/release.yml) | When a `v*` tag is pushed | Publishes the package to PyPI and creates a GitHub release |

All of them are free on a public repository. On days NSE is closed, the daily scan
finds no new data and publishes nothing. The 22:47 run is a backup for evenings when
NSE publishes late; if results are already up, it does nothing.

## Settings reference

All of these live under the repository's **Settings** tab. Only the first one is
required on the main repository; the rest are optional.

### Repository settings

| Setting | Where | Value | Needed for |
|---|---|---|---|
| Pages source | Settings → Pages → Build and deployment → Source | **GitHub Actions** | The dashboard (required) |
| Actions | Actions tab | Enabled (forks: click "I understand my workflows, go ahead and enable them") | Everything |

### Secrets

Settings → Secrets and variables → Actions → **Secrets** tab → New repository secret.
Secrets are encrypted and never shown in logs.

| Secret | Example | Used for |
|---|---|---|
| `TELEGRAM_BOT_TOKEN` | `123456789:AAH...` | Telegram alerts: the bot's token from @BotFather |
| `TELEGRAM_CHAT_ID` | `-1001234567890` or `@mychannel` | Telegram alerts: where to post |

### Variables

Settings → Secrets and variables → Actions → **Variables** tab → New repository variable.

| Variable | Default | Effect |
|---|---|---|
| `SCAN_UNIVERSE` | `nifty500` | Stocks to scan: `nifty50`, `niftynext50`, `nifty100`, `nifty200`, `nifty500`, `midcap50`, `midcap100`, `midcap150`, `smallcap50`, `smallcap100`, `smallcap250` or `all` |
| `SCAN_PERIOD` | `2y` | History kept and scanned. Some scans need a year of data (52-week highs), so don't go below `2y` |
| `ALERT_SCANS` | all scans | Comma-separated scans to include in the Telegram digest, e.g. `breakout52w,volume_spike,golden_cross,vcp_minervini`. `stockscanner list` shows every name |
| `RUN_DAILY` | not set | Forks only: `true` turns on the evening schedule |
| `DEPLOY_PAGES` | not set | Forks only: `true` turns on the dashboard deploy |

Changing `SCAN_UNIVERSE` or `SCAN_PERIOD` takes effect at the next run. A larger
universe or period makes the first run after the change slower, because the extra
history has to be downloaded (about 8 minutes for two years).

To scan a different universe once without changing the variable, start the Daily scan
by hand (Actions → Daily scan → Run workflow) and type the universe in the box.

## Run your own copy (fork)

1. **Fork** the repository on GitHub.
2. In your fork's **Actions** tab, enable workflows.
3. **Settings → Pages → Source: GitHub Actions.**
4. **Settings → Secrets and variables → Actions → Variables:** add `RUN_DAILY` = `true`
   and `DEPLOY_PAGES` = `true`. Optionally set `SCAN_UNIVERSE`, `SCAN_PERIOD` and
   `ALERT_SCANS`.
5. **Actions → Daily scan → Run workflow** to run it now rather than waiting for the
   evening. The first run downloads two years of NSE data and takes about 10 minutes;
   later runs take a minute or two.
6. When it finishes, the Dashboard workflow deploys your site to
   `https://<your-username>.github.io/stockscanner/`.
7. Optional: [Telegram alerts](#telegram-alerts).

Your fork publishes its own `data` branch and dashboard; nothing is shared with the
original repository.

## Telegram alerts

After each new trading session is published, the daily workflow posts a digest like:

```
stockscanner · nifty500 · Thu 24 Dec 2026
1731 matches across 500 stocks

Most scans matched
HDFCAMC (2), HINDPETRO (2), IOC (2)

volume_spike (10): APTUS, CLEAN, ENGINERSIN, GMDCLTD, ...
golden_cross (9): ABB, ABBOTINDIA, ASTERDM, HDFCAMC, ...
breakout52w (3): BELRISE, LAURUSLABS, SAILIFE

Open the dashboard
Not investment advice.
```

Each scan lists up to 10 symbols, followed by a count of the rest. Data warnings (stale data, missing
split adjustments) appear at the top. Long digests are split into several messages.

### 1. Create the bot

1. In Telegram, open a chat with **@BotFather** (the official one, with a blue tick).
2. Send `/newbot`. Give it a display name, then a username ending in `bot`, for
   example `my_nse_scanner_bot`.
3. BotFather replies with a **token** like `123456789:AAH...`. Keep it private: anyone
   with it can post as your bot. If it leaks, send `/revoke` to BotFather for a new one.

### 2. Choose where alerts go and find the chat id

The chat id tells the bot where to post. Pick one:

**Your own private chat with the bot**
1. Open your bot in Telegram and press **Start** (or send any message).
2. In a browser, open `https://api.telegram.org/bot<TOKEN>/getUpdates`, putting your
   token in place of `<TOKEN>`.
3. Find `"chat":{"id":123456789,...}`. That positive number is the chat id.

**A group**
1. Add the bot to the group.
2. Send a message in the group that mentions the bot, e.g. `/start@my_nse_scanner_bot`
   (by default, bots in groups only see commands and mentions).
3. Open the `getUpdates` URL above. The group's id is negative, e.g. `-1001234567890`.

**A channel** (good for sharing with others)
1. Add the bot to the channel as an **administrator** with permission to post messages.
2. For a **public** channel, the chat id is simply its username: `@mychannel`.
3. For a **private** channel, post something in it, then open the `getUpdates` URL and
   look for `"channel_post":{"chat":{"id":-100...`.

If `getUpdates` shows `"result":[]`, send another message and reload: Telegram keeps
updates for only 24 hours.

### 3. Add the secrets

Settings → Secrets and variables → Actions → Secrets → **New repository secret**:

- `TELEGRAM_BOT_TOKEN`: the token from BotFather
- `TELEGRAM_CHAT_ID`: the chat id (or `@channelname`)

Optional: add the variable `ALERT_SCANS` to keep the digest short and focused on the
scans you trade.

### 4. Test it

The workflow alerts only when a **new** session is published, so starting the Daily
scan again on a day that's already published sends nothing. To test right away, send
a digest from your own computer using the published results:

```powershell
Invoke-WebRequest https://vinayaroratech.github.io/stockscanner/results/latest.json -OutFile latest.json
stockscanner alert --results latest.json --dry-run      # preview the text, sends nothing
$env:TELEGRAM_BOT_TOKEN = "123456789:AAH..."
$env:TELEGRAM_CHAT_ID = "-1001234567890"
stockscanner alert --results latest.json --scans breakout52w,volume_spike
```

On macOS or Linux, use `curl -O` and `export TELEGRAM_BOT_TOKEN=...` instead. If this works,
the workflow will work with the same values. The next evening's run sends the first
automatic alert; its log shows "Sent N Telegram message(s)".

`stockscanner alert` options: `--scans` (comma-separated), `--top` (symbols per scan,
default 10), `--dashboard` (link at the end), `--dry-run`.

## PyPI releases (maintainers)

One-time setup on [pypi.org](https://pypi.org) (create an account with 2FA first):

1. Account → **Publishing** → *Add a new pending publisher* → GitHub.
2. Fill in: PyPI project name `stockscanner`, owner `vinayaroratech`, repository
   `stockscanner`, workflow `release.yml`, environment `pypi`.

This uses trusted publishing: GitHub proves to PyPI which workflow is uploading, so no
API token is stored anywhere. Optionally, under Settings → Environments → `pypi`
(created by the first release run), add yourself as a required reviewer so each release
waits for your approval.

To release, follow [CONTRIBUTING.md](../CONTRIBUTING.md#releasing-maintainers):
set the version, date the changelog section, then push a `vX.Y.Z` tag.

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| Dashboard workflow fails at "configure-pages" or "deploy" | Pages is not set to GitHub Actions. Settings → Pages → Source: GitHub Actions, then re-run the Dashboard workflow |
| Dashboard says "Could not load the results" | No daily scan has published yet. Run Actions → Daily scan by hand |
| Dashboard shows an older session with a "stale" warning | NSE hadn't published the day's file by 22:47 IST. The next evening's run catches up |
| Warning: "prices are NOT adjusted for splits or bonuses" | NSE's corporate-actions API didn't answer the GitHub runner. Scans still run; the next successful fetch republishes adjusted results automatically. The run's annotations show NSE's reply |
| Daily scan fails at "Publish results" with "permission denied" | Settings → Actions → General → Workflow permissions: allow read and write, or check no organization policy blocks it |
| No Telegram message | Check the run's "Send the Telegram alert" step. "secrets not set" means a secret name is misspelt. "chat not found" means a wrong chat id, or the bot isn't in the group or channel. "bot was blocked" means you need to press Start in the bot's chat again. The step is skipped when no new session was published |
| Scheduled runs stopped | GitHub turns off scheduled workflows in repositories with no activity for 60 days and sends you an email. Re-enable it under Actions → Daily scan |
| First run is slow | Expected: it downloads the full history once, which takes about 10 minutes. The data is then kept in the Actions cache. If the cache is evicted after 7 days without use, the next run rebuilds it |
