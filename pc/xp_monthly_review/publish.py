#!/usr/bin/env python3
"""Publish scheduled monthly reviews to the Monthly-Audits hub (GitHub Pages) from the PC.

One commit per batch. The local clone (review_config.json "github.repo_dir") belongs to the scheduled run:
it is reset to origin/main before every publish, so never edit files there by hand.
Push uses a fine-grained GitHub token (Contents: read and write on XPStrategy/Monthly-Audits) read from the
GH_TOKEN user environment variable or the file named in "github.token_file". The token is passed to git
for the push only; it is never written to the clone's config.
"""
import base64
import json
import logging
import os
import re
import subprocess
import sys
from pathlib import Path

log = logging.getLogger("monthly_review")
PAGES_BASE = "https://xpstrategy.github.io/Monthly-Audits"
MKT_NAME = {"CA": "Canada", "UK": "United Kingdom", "DE": "Germany", "FR": "France", "AU": "Australia", "MX": "Mexico"}


def git(repo, *args, token=None, check=True):
    pre = []
    if token:
        auth = base64.b64encode(f"x-access-token:{token}".encode()).decode()
        pre = ["-c", f"http.https://github.com/.extraheader=AUTHORIZATION: basic {auth}"]
    r = subprocess.run(["git", "-C", str(repo), *pre, *args], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if check and r.returncode != 0:
        msg = (r.stdout + r.stderr).replace(token or "\0", "***")[-800:]
        raise RuntimeError(f"git {' '.join(args[:2])} failed: {msg}")
    return r


def token(cfg):
    t = os.environ.get("GH_TOKEN")
    if not t and cfg.get("token_file") and Path(cfg["token_file"]).exists():
        t = Path(cfg["token_file"]).read_text(encoding="utf-8").strip()
    if not t:
        raise RuntimeError("No GitHub token: set the GH_TOKEN user environment variable (see SETUP.md)")
    return t


def sync(repo, tok):
    git(repo, "fetch", "origin", "main", token=tok)
    git(repo, "reset", "--hard", "origin/main")
    git(repo, "clean", "-fd", "accounts", "hub")


def patch_page(repo, html_path, sheet_id, gids):
    """Data sheet button + Products link card + long tables trimmed to 10 rows with links to their tabs."""
    sys.path.insert(0, str(Path(repo) / "tools"))
    import link_data_sheet as LDS
    import trim_review_tables as TRT
    url = f"https://docs.google.com/spreadsheets/d/{sheet_id}/edit"
    s = Path(html_path).read_text(encoding="utf-8")
    s = LDS.patch(s, url, gids["Products"])
    s = TRT.patch(s, url, gids)
    Path(html_path).write_text(s, encoding="utf-8")


def publish_one(repo, item, env):
    """item: {client, brand, month, marketplace, html, drive_folder}. Returns the page URL."""
    py, tool = sys.executable, str(Path(repo) / "tools" / "publish_monthly.py")
    mk = item.get("marketplace") or "US"
    if mk == "US":
        cmd = [py, tool, "--repo", str(repo), "--client", item["client"], "--brand", item["brand"], "--month", item["month"],
               "--review", item["html"], "--marketplace", "US", "--note", item["note"]]
        if item.get("drive_folder"):
            cmd += ["--drive-folder", item["drive_folder"]]
    else:
        key = f"{item['month']}-{mk.lower()}"
        cmd = [py, tool, "page", "--repo", str(repo), "--client", item["client"], "--brand", item["brand"], "--key", key,
               "--label", f"{item['month_label']} · {MKT_NAME.get(mk, mk)}", "--file", item["html"], "--note", item["note"]]
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
    if r.returncode != 0:
        raise RuntimeError(f"publish_monthly failed: {(r.stdout + r.stderr)[-1200:]}")
    out = json.loads([ln for ln in r.stdout.splitlines() if ln.startswith("{")][-1])
    return out.get("month") or out.get("page")


def publish_batch(gh, items, prospect_dir, month):
    """Reset the clone, publish every item, commit once, push. Retries once if main moved meanwhile."""
    repo = Path(gh["repo_dir"]); tok = token(gh)
    env = dict(os.environ, PYTHONUTF8="1", XP_AUDIT_SCRIPTS=str(prospect_dir))
    for attempt in (1, 2):
        sync(repo, tok)
        urls = {}
        for it in items:
            try:
                urls[it["key"]] = publish_one(repo, it, env)
            except Exception as e:
                log.error("    publish %s failed: %s", it["key"], e)
                urls[it["key"]] = None
        git(repo, "add", "accounts", "hub")
        if not git(repo, "status", "--porcelain", check=False).stdout.strip():
            return urls
        names = ", ".join(it["brand"] + ("" if (it.get("marketplace") or "US") == "US" else f" {it['marketplace']}") for it in items if urls.get(it["key"]))
        git(repo, "-c", f"user.name={gh.get('user_name', 'XP Monthly Review Bot')}", "-c", f"user.email={gh.get('user_email', 'audits@xpstrategy.com')}",
            "commit", "-q", "-m", f"Scheduled monthly reviews {month}: {names}")
        r = git(repo, "push", "origin", "HEAD:main", token=tok, check=False)
        if r.returncode == 0:
            log.info("    pushed %d page(s) to Monthly-Audits", sum(1 for u in urls.values() if u))
            return urls
        log.warning("    push rejected (attempt %d), main moved; publishing again on top of it", attempt)
    raise RuntimeError("push to Monthly-Audits failed twice")
