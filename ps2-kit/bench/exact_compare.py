"""Compare sellers on the same buyer messages, taking the AI buyer's randomness out of the comparison.

The local model can answer the same history differently from run to run, so two live runs differ even when the two
sellers behave the same. Here a candidate seller reads a saved conversation. While it decides as the saved seller did,
nothing changes. At the first different decision:
    accept or walk away   the result is known exactly and is scored
    a different offer     the buyer's answer is unknown; counted, not scored

    python bench/exact_compare.py bench/results/eval_big707.jsonl --saved new --candidate stall_accept
"""
import argparse
import json
import os
import statistics
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "bench"))

import llm_eval as le  # noqa: E402
from evaluate import score_one  # noqa: E402


def decision(m):
    return m.get("type"), [(i["sku"], i["qty"], i["unit_price"]) for i in m.get("items") or []]


def rescore(cls, row, scenario):
    """(score, kind): kind is 'same', 'accept', 'walk' or 'unknown' (score None)."""
    seller = cls(le.STORE, le.POLICY)
    seller.start(row["id"])
    transcript, last_bid = row["transcript"], None
    for k, m in enumerate(transcript):
        if m["from"] != "buyer":
            continue
        items = m.get("items")
        if m.get("type") in ("request", "counter") and items and all("unit_price" in i for i in items):
            last_bid = items
        if k + 1 >= len(transcript) or transcript[k + 1]["from"] != "seller":
            continue
        out, saved = seller.respond(json.loads(json.dumps(m))), transcript[k + 1]
        if decision(out) == decision(saved):
            continue
        if out["type"] in ("accept", "walk_away"):
            deal = last_bid if out["type"] == "accept" else None
            result = {"id": row["id"], "ended": "deal" if deal else "seller_walked", "deal": deal,
                      "rounds": m["round"], "violations": []}
            scored = score_one(result, scenario, le.STORE, le.POLICY)
            # The kit only counts policy violations inside a negotiation, so check the accepted bid here.
            assert not deal or not le.run_negotiation.__globals__["check_items"](deal, le.STORE, le.POLICY)
            return scored["score"], "accept" if deal else "walk"
        return None, "unknown"
    return row["score"], "same"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("path")
    ap.add_argument("--saved", default="new")
    ap.add_argument("--candidate", required=True)
    a = ap.parse_args()
    with open(a.path, encoding="utf-8") as fh:
        rows = [r for r in map(json.loads, filter(str.strip, fh)) if r["seller"] == a.saved]
    # Every buyer set a file might use, so the scenarios can be rebuilt from the seed.
    names = {r["persona"] for r in rows}
    buyer_map = next(m for m in le.BUYER_SETS.values() if names <= set(m))
    n = max(int(r["id"].split("-")[-1]) for r in rows) + 1
    scen = {s["id"]: s for s in le.public_buyers.make_scenarios(le.STORE, le.POLICY, n, rows[0]["seed"], buyer_map)}
    out = [(r, rescore(le.SELLERS[a.candidate], r, scen[r["id"]])) for r in rows]
    known = [(r, s, kind) for r, (s, kind) in out if s is not None]
    kinds = {k: sum(kind == k for _, (_, kind) in out) for k in ("same", "accept", "walk", "unknown")}
    diff = [s - r["score"] for r, s, _ in known]
    print(f"{os.path.basename(a.path)}: {a.candidate} against {a.saved}, n={len(rows)} {kinds}")
    print(f"   on the {len(known)} scorable: {a.saved} {100 * statistics.fmean(r['score'] for r, _, _ in known):.2f}  "
          f"{a.candidate} {100 * statistics.fmean(s for _, s, _ in known):.2f}  "
          f"difference {100 * statistics.fmean(diff):+.2f}  "
          f"better {sum(d > 1e-9 for d in diff)}  worse {sum(d < -1e-9 for d in diff)}")


if __name__ == "__main__":
    main()
