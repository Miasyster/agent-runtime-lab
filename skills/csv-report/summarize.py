"""Usage: summarize.py <csv> [group_col] [value_col]  -> markdown on stdout (stdlib only)."""
import csv
import sys
from collections import defaultdict

path = sys.argv[1]
group = sys.argv[2] if len(sys.argv) > 2 else None
value = sys.argv[3] if len(sys.argv) > 3 else None
with open(path, newline="") as f:
    rows = list(csv.DictReader(f))
print(f"# Report for {path}\n\nRows: {len(rows)}\n")
if group and value:
    totals = defaultdict(float)
    for r in rows:
        totals[r[group]] += float(r[value])
    print(f"| {group} | total {value} |\n|---|---|")
    for k in sorted(totals):
        print(f"| {k} | {totals[k]:.2f} |")
