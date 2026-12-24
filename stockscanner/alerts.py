"""Telegram alerts for the daily results.

    stockscanner alert --results site/results/latest.json --dry-run

The bot token and chat id come from the TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID
environment variables (repository secrets in the GitHub workflow), never from files or
arguments, so they don't end up in shell history or logs.

To get them: talk to @BotFather on Telegram and send /newbot for the token; add the bot
to your channel or group (as an admin for channels), or message it directly, then read
the chat id from https://api.telegram.org/bot<token>/getUpdates.
"""
from __future__ import annotations

import datetime as dt
import html
import time
from collections import Counter
from typing import Any

import requests

API = "https://api.telegram.org"
LIMIT = 4096            # Telegram's maximum message length


class AlertError(RuntimeError):
    pass


def _day(iso: str) -> str:
    return dt.date.fromisoformat(iso).strftime("%a %d %b %Y")


def format_alert(report: dict[str, Any], scans: list[str] | None = None, top: int = 10,
                 dashboard_url: str | None = None) -> list[str]:
    """The digest as Telegram HTML messages, each within the length limit."""
    e = html.escape
    wanted = [s for s in (scans or list(report["scans"])) if s in report["scans"]]
    by_scan: dict[str, list[str]] = {}
    for m in report["matches"]:
        by_scan.setdefault(m["scan"], []).append(m["symbol"])

    head = [f"<b>stockscanner · {e(report['universe'])} · {_day(report['as_of'])}</b>",
            f"{len(report['matches'])} matches across {report['scanned']} stocks"]
    if report.get("stale"):
        head.append(f"⚠️ Data is older than the expected session ({e(str(report['expected_session']))}).")
    head += [f"⚠️ {e(w)}" for w in report.get("warnings", [])]

    hits = Counter(m["symbol"] for m in report["matches"] if m["scan"] in wanted)
    leaders = [f"{e(s)} ({n})" for s, n in hits.most_common(top) if n > 1]
    if leaders:
        head += ["", "<b>Most scans matched</b>", ", ".join(leaders)]

    lines = []
    for name in sorted(wanted, key=lambda n: (-len(by_scan.get(n, [])), n)):
        syms = sorted(by_scan.get(name, []))
        if not syms:
            continue
        more = f" +{len(syms) - top}" if len(syms) > top else ""
        lines.append(f"<b>{e(name)}</b> ({len(syms)}): {e(', '.join(syms[:top]))}{more}")
    if not lines:
        lines.append("No matches for the selected scans today.")

    tail = []
    if dashboard_url:
        tail.append(f'<a href="{e(dashboard_url, quote=True)}">Open the dashboard</a>')
    tail.append("<i>Not investment advice.</i>")

    messages, cur = [], "\n".join(head) + "\n"
    for line in ["", *lines, "", *tail]:
        if len(cur) + len(line) + 1 > LIMIT:
            messages.append(cur.rstrip())
            cur = ""
        cur += line[:LIMIT - 1] + "\n"
    if cur.strip():
        messages.append(cur.rstrip())
    return messages


def send_telegram(token: str, chat_id: str, messages: list[str],
                  session: requests.Session | None = None, retries: int = 3) -> None:
    """Send each message in order. Errors never include the token."""
    if not token or not chat_id:
        raise AlertError("TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID must both be set")
    s = session or requests.Session()
    for text in messages:
        payload = {"chat_id": chat_id, "text": text, "parse_mode": "HTML",
                   "disable_web_page_preview": True}
        for attempt in range(retries):
            try:
                r = s.post(f"{API}/bot{token}/sendMessage", json=payload, timeout=20)
            except requests.RequestException as ex:
                err = type(ex).__name__     # the message would contain the URL, and so the token
            else:
                if r.status_code == 200:
                    break
                try:
                    body = r.json()
                except ValueError:
                    body = {}
                err = f"HTTP {r.status_code}: {body.get('description', 'no description')}"
                if r.status_code == 429:
                    time.sleep(float(body.get("parameters", {}).get("retry_after", 3)))
                    continue
                if 400 <= r.status_code < 500:
                    raise AlertError(f"Telegram refused the message ({err})")
            time.sleep(2 * (attempt + 1))
        else:
            raise AlertError(f"could not reach Telegram ({err})")
