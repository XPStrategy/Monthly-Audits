"""Link a review page to its account data sheet (Google Sheet) and move the Products table there.

Two targeted edits, both idempotent (wrapped in markers, so a re-run replaces them):
  1. Trends heading gets a "Data sheet" button, styled like the bulk-upload buttons.
  2. The "Top Advertised Products" card in the Products section is replaced by a short card that keeps
     its one-line summary and links to the sheet's Products tab. The bulk product-push file, the
     inventory note and everything else on the page stay as they are.

Usage: python3 tools/link_data_sheet.py targets.json [--pdf]
targets.json: {key: {slug, page, sheet_id, products_gid}}
--pdf re-renders <page>.pdf and updates pdf_state.json the same way publish_monthly.enhance_folder does.
"""
import hashlib, json, os, re, sys

ICON = ('<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">'
        '<rect x="3" y="3" width="18" height="18" rx="2"/><path d="M3 9h18M3 15h18M9 3v18"/></svg>')
H2_A, H2_B = "<!--sheet:h2-->", "<!--/sheet-->"
PR_A, PR_B = "<!--sheet:products-->", "<!--/sheet:products-->"


def card_end(s, start):
    depth = 0
    for m in re.finditer(r"<(/?)div\b", s[start:]):
        depth += -1 if m.group(1) else 1
        if depth == 0:
            return start + s[start:].find(">", m.start()) + 1
    raise ValueError("unclosed card")


def patch(s, url, gid):
    # 1. Trends heading button
    btn = (f'{H2_A}<span class="h2-dl"><a class="dl-btn" href="{url}" target="_blank" rel="noopener">'
           f'{ICON}Data sheet</a></span>{H2_B}')
    if H2_A in s:
        s = re.sub(re.escape(H2_A) + ".*?" + re.escape(H2_B), btn, s, count=1, flags=re.S)
    else:
        assert s.count("<h2>Trends</h2>") == 1, "Trends heading not found once"
        s = s.replace("<h2>Trends</h2>", f'<h2 class="has-dl">Trends{btn}</h2>', 1)
    # 2. Products card
    if PR_A in s:
        i = s.index(PR_A); j = s.index(PR_B, i) + len(PR_B)
        summary = re.search(r'<p class="sub" data-keep="1">(.*?)</p>', s[i:j], re.S)
        summary = summary.group(1) if summary else ""
    else:
        h = s.index('<section id="products">') if '<section id="products">' in s else s.index("<h2>Products")
        i = s.index('<div class="card"><h3>Top Advertised Products', h)
        j = card_end(s, i)
        tail = re.findall(r'<p class="sub">([^<]*advertised ASIN[^<]*)</p>', s[i:j])
        summary = tail[-1] if tail else ""
    new = (f'{PR_A}<div class="card"><h3>Products</h3>'
           + (f'<p class="sub" data-keep="1">{summary}</p>' if summary else "")
           + '<p class="sub">The ASIN table (last 30 vs prior 30 days: ad spend, share, ad sales, ACoS, ad CVR, '
             'total sales, average price, unit session %) now lives in the account data sheet, with inventory '
             'health and under-invested flags.</p>'
           + f'<p style="margin:12px 0 0"><a class="dl-btn" href="{url}#gid={gid}" target="_blank" rel="noopener">'
             f'{ICON}Open Products tab</a></p></div>{PR_B}')
    return s[:i] + new + s[j:]


def main():
    targets = json.load(open(sys.argv[1]))
    do_pdf = "--pdf" in sys.argv
    repo = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    sys.path.insert(0, os.path.join(repo, "tools"))
    for key, t in targets.items():
        folder = os.path.join(repo, "accounts", t["slug"])
        path = os.path.join(folder, t["page"])
        url = f"https://docs.google.com/spreadsheets/d/{t['sheet_id']}/edit"
        s = open(path, encoding="utf-8").read()
        out = patch(s, url, t["products_gid"])
        if out != s:
            open(path, "w", encoding="utf-8").write(out)
        print(key, t["page"], "changed" if out != s else "unchanged", len(s) - len(out))
        if do_pdf:
            import site_enhance as SE
            raw = re.sub(re.escape(SE.MARK_A) + r".*?" + re.escape(SE.MARK_B), "", out, flags=re.S)
            h = hashlib.sha256(raw.encode()).hexdigest()
            sp = os.path.join(folder, "pdf_state.json")
            state = json.load(open(sp)) if os.path.exists(sp) else {}
            if state.get(t["page"]) != h:
                SE.render_pdf(path, os.path.join(folder, t["page"][:-5] + ".pdf"))
                state[t["page"]] = h
                json.dump(state, open(sp, "w"), indent=1)


if __name__ == "__main__":
    main()
