#!/usr/bin/env python3
"""Merge the AMC action reports into one query per pack, for one account.

Each report keeps its own SQL (sql/NN_*.sql). Its CTE names get a report prefix so they cannot
collide, every final SELECT gets a leading `report` column, and every metric is cast to DOUBLE and
padded to NMET columns so all branches UNION cleanly. No pre-aggregated CTE is joined or re-selected
(that blanks AMC labels), so privacy behaviour is the same as running the reports one by one.

Packs:
  A (90 days, end = last complete day):  09 10 15 23 24
  B (12-13 months):                       11 17 18
  C (paid, FSI + ARP, as long as allowed): 13 14

Usage: python3 pack.py A --brand-terms "brand one,brand two" > packA.sql
"""
import re, sys, os, argparse

HERE = os.path.dirname(os.path.abspath(__file__))
PACKS = {"A": ["09", "10", "15", "23"], "A24": ["24"], "B": ["18"], "B11": ["11"], "B17": ["17"], "C": ["13", "14"]}
NMET = 10
ALIASED = [False]


def load(num):
    f = [x for x in os.listdir(os.path.join(HERE, "sql")) if x.startswith(num + "_")][0]
    s = open(os.path.join(HERE, "sql", f)).read()
    s = "\n".join(l for l in s.splitlines() if not l.strip().startswith("--"))
    s = re.sub(r"[ \t]+--[^\n]*", "", s)
    return s.strip()


def split_top(s, sep=","):
    """Split on sep at paren depth 0, outside quotes."""
    out, depth, cur, q = [], 0, "", False
    i = 0
    while i < len(s):
        c = s[i]
        if c == "'":
            q = not q
        if not q:
            if c == "(":
                depth += 1
            elif c == ")":
                depth -= 1
        if not q and depth == 0 and s.startswith(sep, i):
            out.append(cur); cur = ""; i += len(sep); continue
        cur += c; i += 1
    out.append(cur)
    return out


def find_top(s, word):
    """Index of the first `word` (e.g. '\nFROM ') at depth 0 outside quotes."""
    depth, q = 0, False
    for i, c in enumerate(s):
        if c == "'":
            q = not q
        if q:
            continue
        if c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
        elif depth == 0 and s.startswith(word, i):
            return i
    return -1


def split_with(sql):
    """-> (list of (name, body)), final_select"""
    if not sql.upper().startswith("WITH"):
        return [], sql
    s = sql[4:].strip()
    ctes = []
    while True:
        m = re.match(r"(\w+)\s+AS\s*\(", s)
        if not m:
            break
        name = m.group(1); i = m.end(); depth = 1; q = False
        while depth:
            c = s[i]
            if c == "'":
                q = not q
            if not q:
                depth += c == "("; depth -= c == ")"
            i += 1
        ctes.append((name, s[m.end():i - 1]))
        s = s[i:].lstrip()
        if s.startswith(","):
            s = s[1:].lstrip()
        else:
            break
    return ctes, s


def pack_report(num, brand_like):
    sql = load(num).replace("{BRAND_LIKE}", brand_like)
    ctes, final = split_with(sql)
    names = [n for n, _ in ctes]
    def ren(t):
        for n in sorted(names, key=len, reverse=True):
            t = re.sub(r"(?<![\w.'])" + n + r"(?=[\s.,)\n]|$)", f"r{num}_{n}", t)
        return t
    ctes = [(f"r{num}_{n}", ren(b)) for n, b in ctes]
    branches = []
    for br in split_top(ren(final), "UNION ALL"):
        br = br.strip()
        assert br.upper().startswith("SELECT"), br[:60]
        fi = find_top(br, "\nFROM ")
        if fi < 0:
            fi = find_top(br, " FROM ")
        cols = split_top(br[6:fi])
        cols = [c.strip() for c in cols]
        dims, mets = cols[:3], cols[3:]
        def strip_alias(c):
            m = re.match(r"(.*)\s+AS\s+\w+\s*$", c, flags=re.S | re.I)
            return m.group(1) if m and not c.upper().startswith("CAST(") or (m and c.upper().count(" AS ") > 1) else c
        def expr(c):
            m = re.match(r"^(.*?)\s+AS\s+(\w+)\s*$", c, flags=re.S)
            # only treat a trailing 'AS name' as alias when parens are balanced before it
            if m and m.group(1).count("(") == m.group(1).count(")"):
                return m.group(1)
            return c
        d = [expr(c) for c in dims]
        def cast(e):
            e = e.strip()
            if re.fullmatch(r"CAST\(NULL AS \w+\)", e):
                return "CAST(NULL AS DOUBLE)"
            return f"CAST({e} AS DOUBLE)"
        m_ = [cast(expr(c)) for c in mets]
        assert len(m_) <= NMET, (num, len(m_))
        m_ += ["CAST(NULL AS DOUBLE)"] * (NMET - len(m_))
        if not branches and not ALIASED[0]:
            sel = (f"SELECT '{num}' AS report, {d[0]} AS view_level, {d[1]} AS dim_1, {d[2]} AS dim_2, "
                   + ", ".join(f"{x} AS m{i+1}" for i, x in enumerate(m_)))
            ALIASED[0] = True
        else:
            sel = f"SELECT '{num}', {d[0]}, {d[1]}, {d[2]}, " + ", ".join(m_)
        branches.append(sel + br[fi:])
    return ctes, branches


def build(pack, brand_terms):
    terms = [t.strip().lower().replace("'", "") for t in brand_terms if t.strip()]
    like = "\n      OR ".join(f"LOWER(s.customer_search_term) LIKE '%{t}%'" for t in terms) or "1 = 0"
    all_ctes, all_br = [], []
    ALIASED[0] = False
    for num in PACKS[pack]:
        c, b = pack_report(num, like)
        all_ctes += c; all_br += b
    out = ""
    if all_ctes:
        out = "WITH\n" + ",\n".join(f"{n} AS ({b})" for n, b in all_ctes) + "\n"
    return out + "\nUNION ALL\n".join(all_br)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("pack", choices=list(PACKS))
    ap.add_argument("--brand-terms", default="")
    a = ap.parse_args()
    print(build(a.pack, a.brand_terms.split(",")))


def compact(sql):
    """Collapse whitespace outside quotes so the pack fits comfortably in an API call."""
    out, q, prev_space = [], False, False
    for c in sql:
        if c == "'":
            q = not q
        if not q and c in " \t\n":
            if not prev_space:
                out.append(" ")
            prev_space = True
            continue
        prev_space = False
        out.append(c)
    return "".join(out).strip()
