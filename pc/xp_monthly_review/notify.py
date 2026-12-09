#!/usr/bin/env python3
"""Slack posts for the scheduled monthly reviews, sent as the XP Performance Bot (token in xp_tacos_bot/config.json).

- Each client alert channel (xp_budget_bot/config.json "channels", fallback "fallback_channels"): one message per
  account when its new review is live (all of the account's markets in one message).
- #xps-alerts (review_config.json "slack.alerts_channel"): one summary per batch, including accounts that failed
  or were skipped, so nothing goes missing silently.
"""
import logging
import requests

log = logging.getLogger("monthly_review")
API = "https://slack.com/api/"


class Slack:
    def __init__(self, token, dry=False):
        self.h = {"Authorization": f"Bearer {token}"}
        self.dry = dry

    def post(self, channel, text):
        if self.dry:
            log.info("    [slack dry run] %s\n%s", channel, text)
            return True
        for attempt in (1, 2):
            r = requests.post(API + "chat.postMessage", headers=self.h, json={"channel": channel, "text": text,
                                                                           "unfurl_links": False}, timeout=30)
            d = r.json()
            if d.get("ok"):
                return True
            if d.get("error") == "not_in_channel" and attempt == 1:
                j = requests.post(API + "conversations.join", headers=self.h, json={"channel": channel}, timeout=30).json()
                if j.get("ok"):
                    continue
                log.warning("    slack: cannot join %s (%s); invite the XP Performance Bot to the channel", channel, j.get("error"))
            else:
                log.warning("    slack: post to %s failed: %s", channel, d.get("error"))
            return False


def fmt_alerts(a):
    return f"High {a.get('high', 0)} / Watch {a.get('watch', 0)} / Info {a.get('info', 0)}"


def client_message(brand, month_label, rows):
    """rows: one per market {marketplace, url, sheet_url, alerts, lead_alert, l30}"""
    lines = [f"*Monthly Account Review: {brand}, {month_label}* is live."]
    for r in rows:
        mk = r.get("marketplace") or "US"
        lines.append(f"{mk}: <{r['url']}|Open review> · {fmt_alerts(r['alerts'])}"
                     + (f" · <{r['sheet_url']}|Data sheet>" if r.get("sheet_url") else ""))
        if r.get("lead_alert"):
            lines.append(f"Top alert: {r['lead_alert']}")
    lines.append(f"Window: {rows[0]['l30']}. Next step: review the High alerts and the bulk files on the page.")
    return "\n".join(lines)


def batch_message(batch, month_label, results, dry=False):
    ok = [r for r in results if r.get("status") == "ok" and r.get("url")]
    bad = [r for r in results if r not in ok]
    lines = [f"*Monthly Account Reviews, {month_label}, batch {batch}*: {len(ok)} {'built (not published)' if dry else 'published'}, {len(bad)} need attention."]
    for r in ok:
        name = r["account"] + ("" if (r.get("marketplace") or "US") == "US" else f" {r['marketplace']}")
        flags = []
        if not r.get("qa_passed", True):
            flags.append("QA failed")
        if not r.get("seller_central"):
            flags.append("ads only")
        if not r.get("sheet_url"):
            flags.append("no data sheet")
        lines.append(f"- <{r['url']}|{name}>: {fmt_alerts(r['alerts'])}" + (f" ({', '.join(flags)})" if flags else ""))
    for r in bad:
        name = r["account"] + ("" if (r.get("marketplace") or "US") == "US" else f" {r['marketplace']}")
        lines.append(f"- {name}: {r.get('status')}: {r.get('error') or r.get('step') or 'not published'}")
    if bad:
        lines.append("Action: re-run the failed accounts with run_review.bat --only \"<account>\" after checking the log.")
    return "\n".join(lines)
