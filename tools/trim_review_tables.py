"""Move the long review tables to the account data sheet and keep the page short.

Per page (all edits wrapped in <!--sheet:card:N--> markers so they can be found and checked):
  - Trends: the Monthly Detail and Weekly Detail tables are replaced by one card linking to the
    sheet's Monthly and Weekly tabs.
  - Campaigns: the "Campaigns with Spend in the Last 30 Days" table is replaced by a card linking to
    the Campaigns tab.
  - Wasted spend, harvest, Search Query Performance and budget tables keep their first 10 rows, with a
    line linking to the full table in the sheet.
Charts, tiles, notes, bulk files and every other card stay as they are.

Usage: python3 tools/trim_review_tables.py targets.json gids.json [--pdf]
targets.json: {key: {slug, page, sheet_id}}; gids.json: {key: {tab title: gid}}
"""
import hashlib, json, os, re, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from link_data_sheet import ICON, card_end  # noqa: E402

KEEP = 10
REPLACE = {"Monthly Detail": None, "Weekly Detail": None, "Campaigns with Spend": "Campaigns (L30)"}
TRIM = {"Zero-order search terms": "Wasted Spend", "Top zero-order search terms": "Wasted Spend",
        "Top zero-order keywords": "Wasted Spend", "Converting search terms": "Harvest",
        "Search Query Performance": "Search Query Performance",
        "Campaigns reaching their daily budget": "Budgets", "Budget-constrained campaigns": "Budgets"}


def btn(href, label):
    return f'<a class="dl-btn" href="{href}" target="_blank" rel="noopener">{ICON}{label}</a>'


def card_at(s, title):
    i = s.find("<h3>" + title)
    if i < 0:
        return None
    a = s.rfind('<div class="card', 0, i)
    return a, card_end(s, a)


def patch(s, url, gids):
    if "<!--sheet:card:" in s:
        return s
    n = [0]

    def wrap(x):
        n[0] += 1
        return f"<!--sheet:card:{n[0]}-->{x}<!--/sheet:card:{n[0]}-->"

    # 1. Monthly + Weekly detail -> one link card where Monthly Detail was
    m, w = card_at(s, "Monthly Detail"), card_at(s, "Weekly Detail")
    if m and w:
        new = wrap('<div class="card"><h3>Monthly and Weekly Detail</h3><p class="sub">The 24-month and 13-week tables '
                   'are in the account data sheet.</p><p style="margin:12px 0 0;display:flex;gap:8px;flex-wrap:wrap">'
                   + btn(f"{url}#gid={gids['Monthly (24 months)']}", "Monthly (24 months)")
                   + btn(f"{url}#gid={gids['Weekly (13 weeks)']}", "Weekly (13 weeks)") + "</p></div>")
        (a1, b1), (a2, b2) = sorted([m, w])
        s = s[:a1] + (new if (a1, b1) == m else "") + s[b1:a2] + (new if (a2, b2) == m else "") + s[b2:]
    # 2. Campaigns table -> link card
    c = card_at(s, "Campaigns with Spend")
    if c:
        a, b = c
        nrows = s[a:b].split("<tbody", 1)[1].count("<tr")
        sub = re.search(r'<p class="(?:sub|note)"[^>]*>([^<]*Top \d+ of \d+[^<]*)</p>', s[a:b])
        lead = f"{nrows} campaigns" if not sub else sub.group(1).split(" by spend")[0].replace("Top", "The top") + " campaigns by spend"
        new = wrap(f'<div class="card"><h3>Campaigns with Spend in the Last 30 Days</h3><p class="sub">{lead}, with '
                   'budget, status, spend and ACoS vs the prior 30 days and flags, are in the account data sheet.</p>'
                   f'<p style="margin:12px 0 0">{btn(url + "#gid=" + str(gids["Campaigns (L30)"]), "Open Campaigns tab")}</p></div>')
        s = s[:a] + new + s[b:]
    # 3. Trim long tables to the first 10 rows
    for title, tab in TRIM.items():
        c = card_at(s, title)
        if not c or tab not in gids:
            continue
        a, b = c
        card = s[a:b]
        t0 = card.find("<tbody")
        if t0 < 0:
            continue
        t1 = card.find("</tbody>", t0)
        body = card[t0:t1]
        rows = list(re.finditer(r"(?s)<tr[^>]*>.*?</tr>", body))
        if len(rows) <= KEEP:
            continue
        body2 = body[:rows[KEEP - 1].end()]
        tend = card.find("</table>", t1) + 8
        tail = card[tend:]
        close = card[t1:tend]
        more = (f'<p class="sub" style="margin-top:8px">Showing the first {KEEP} of {len(rows)}. '
                f'<a href="{url}#gid={gids[tab]}" target="_blank" rel="noopener">Full table in the data sheet ({tab} tab)</a>.</p>')
        # keep the table's wrapper div intact: insert the line after the table's closing wrapper
        wrapper_close = tail.find("</div>")
        new_card = card[:t0] + body2 + close + tail[:wrapper_close + 6] + more + tail[wrapper_close + 6:]
        s = s[:a] + wrap(new_card) + s[b:]
    return s


def main():
    T = json.load(open(sys.argv[1])); G = json.load(open(sys.argv[2]))
    do_pdf = "--pdf" in sys.argv
    repo = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    for key, t in T.items():
        folder = os.path.join(repo, "accounts", t["slug"]); path = os.path.join(folder, t["page"])
        url = f"https://docs.google.com/spreadsheets/d/{t['sheet_id']}/edit"
        s = open(path, encoding="utf-8").read()
        out = patch(s, url, G[key])
        if out != s:
            open(path, "w", encoding="utf-8").write(out)
        print(key, "changed" if out != s else "unchanged", len(s) - len(out), out.count("<!--sheet:card:") // 1)
        if do_pdf and out != s:
            import site_enhance as SE
            raw = re.sub(re.escape(SE.MARK_A) + r".*?" + re.escape(SE.MARK_B), "", out, flags=re.S)
            h = hashlib.sha256(raw.encode()).hexdigest()
            sp = os.path.join(folder, "pdf_state.json")
            state = json.load(open(sp)) if os.path.exists(sp) else {}
            SE.render_pdf(path, os.path.join(folder, t["page"][:-5] + ".pdf"))
            state[t["page"]] = h
            json.dump(state, open(sp, "w"), indent=1)


if __name__ == "__main__":
    main()
