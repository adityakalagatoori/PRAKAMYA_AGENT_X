"""Task B2: does the REAL pipeline (demo_server runs) sell more units of a SKU than its stock?

Read-only: reads ps2-kit/outputs/audit.jsonl and sums units in closed deals per SKU against store.csv stock.
"""
import csv
import json
import os
import collections

HERE = os.path.dirname(os.path.abspath(__file__))
KIT = os.path.dirname(HERE)
stock = {r["sku"]: int(r["stock"]) for r in csv.DictReader(open(os.path.join(KIT, "store.csv"), encoding="utf-8"))}
sold = collections.Counter()
runs = deals = 0
with open(os.path.join(KIT, "outputs", "audit.jsonl"), encoding="utf-8") as fh:
    for line in fh:
        rec = json.loads(line)
        runs += 1
        if rec.get("deal"):
            deals += 1
            for it in rec["deal"]:
                sold[it["sku"]] += it["qty"]
over = {s: (q, stock[s]) for s, q in sold.items() if q > stock[s]}
out = {"audit_runs": runs, "deals": deals, "skus_sold": len(sold),
       "skus_where_units_sold_exceed_stock": len(over),
       "examples_sold_vs_stock": dict(list(over.items())[:8]),
       "max_ratio_sold_over_stock": max((q / s for s, (q, s) in ((k, v) for k, v in over.items()) if s), default=None)}
print(json.dumps(out, indent=1))
