#!/usr/bin/env python3
"""padq.py <sql-file or -> : one big pad on the first output row only, NULL elsewhere (row-count independent)."""
import re, sys
s = open(sys.argv[1]).read() if len(sys.argv) > 1 and sys.argv[1] != '-' else sys.stdin.read()
n = [0]
def rep(m):
    n[0] += 1
    return "CASE WHEN ROW_NUMBER() OVER () = 1 THEN repeat('x', 160000) END" if n[0] == 1 else "NULL"
print(re.sub(r"repeat\('x', \d+\)", rep, s))
