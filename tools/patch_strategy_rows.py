#!/usr/bin/env python3
"""Patch the Strategy tab of already-published review pages (no data re-pull).

    python3 tools/patch_strategy_rows.py accounts/<client>-<hex>/<yyyy-mm>.html [...]

Renames the two defense rows and lists all seven strategies, adding a "no spend" row for every strategy the
page did not show (a strategy was hidden when it had no spend in the review's last 30 days).
Re-runnable: a page that already has seven rows and the new names is left unchanged.
"""
import re, sys

ORDER = ["Brand Defense (branded keywords)", "PDP Defense (own ASINs)", "Generic Keywords", "Category Targeting",
         "Competitor Keywords", "Competitor Conquest (ASINs)", "Auto Discovery"]
OLD = {"Brand Defense (own ASINs)": "PDP Defense (own ASINs)", "Branded Keywords": "Brand Defense (branded keywords)"}
NOTE_NEW = ("Every Sponsored Products and Sponsored Brands target in the last 30 days, classified by what it targets. "
            "Brand Defense = keywords with the brand's own terms; PDP Defense = product targets on the brand's own ASINs "
            "(its own detail pages). All seven strategies are always listed.")


def patch(path):
    h = open(path, encoding="utf8").read()
    m = re.search(r'<section id="strategy">.*?</section>', h, re.S)
    if not m:
        return "no strategy section"
    sec = m.group(0)
    for a, b in OLD.items():                       # rename everywhere in the tab (table, legend, bars)
        sec = sec.replace(a, b)
    t = re.search(r'(<table class="data compact bucket">.*?<tbody>)(.*?)(</tbody></table>)', sec, re.S)
    if not t:
        return "no strategy table"
    rows = {re.sub(r"<[^>]+>", "", re.search(r"<td[^>]*>(.*?)</td>", r, re.S).group(1)).strip(): r for r in re.findall(r"<tr>.*?</tr>", t.group(2), re.S)}
    sym = next((mm.group(1) for r in rows.values() for mm in [re.search(r'<td class="num">([^\d<]+)[\d,]+</td>', r)] if mm), "$")
    zero = lambda n: (f'<tr><td class="">{n}</td><td class="num"><span class="neu">no spend</span></td><td class="num">{sym}0</td>'
                      '<td class="num">0.0%</td>' + '<td class="num">—</td>' * 5 + "</tr>")
    missing = [n for n in ORDER if n not in rows]
    body = "".join(rows.get(n) or zero(n) for n in ORDER) + "".join(r for n, r in rows.items() if n not in ORDER)
    sec = sec.replace(t.group(0), t.group(1) + body + t.group(3))
    sec = re.sub(r'<p class="sub" data-zero>.*?</p>', "", sec)
    if missing:
        sec = sec.replace(t.group(1) + body + t.group(3), t.group(1) + body + t.group(3) +
                          f'<p class="sub" data-zero>No spend in the review\'s last 30 days: {", ".join(missing)}.</p>', 1)
    sec = re.sub(r'(<h2>Strategy Mix</h2>\s*<p class="note">).*?(</p>)', lambda mm: mm.group(1) + NOTE_NEW + mm.group(2), sec, count=1, flags=re.S)
    if sec == m.group(0):
        return "unchanged"
    open(path, "w", encoding="utf8").write(h[:m.start()] + sec + h[m.end():])
    return f"patched ({len(missing)} row{'s' if len(missing) != 1 else ''} added: {', '.join(missing) or 'none'})"


if __name__ == "__main__":
    for p in sys.argv[1:]:
        print(p, "->", patch(p))
