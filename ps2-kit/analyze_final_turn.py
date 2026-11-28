"""Final-turn analysis: when does a round-10 floor offer close, as a function of the buyer's last bid?

For every negotiation that reaches round 10 with no deal yet, record:
  share    = buyer's round-10 bid total / our floor total (over the basket lines)
  closed   = whether the buyer accepted our round-10 floor offer (deal on its round-11 turn)
Then tabulate the close rate by share bucket. This is an empirical check on WALK_BELOW, using
many seeds, so the threshold is not tuned on a single case.

Usage: python analyze_final_turn.py --seeds 0-29 --n 210
"""
import argparse
import random
from collections import defaultdict

import my_seller
from buyers import make_scenarios as _unused  # noqa: F401  (ensures the kit module imports cleanly)
import buyers as public_buyers
from harness import check_items, load_policy, load_store, run_negotiation

STORE = load_store()
POLICY = load_policy()
BUCKETS = [0.0, 0.5, 0.6, 0.7, 0.8, 0.85, 0.9, 0.95, 1.01]


def bucket(x):
    for lo, hi in zip(BUCKETS, BUCKETS[1:]):
        if lo <= x < hi:
            return f"[{lo:.2f},{hi:.2f})"
    return "other"


def run(seeds, n):
    rows = []
    for seed in seeds:
        scenarios = public_buyers.make_scenarios(STORE, POLICY, n, seed, public_buyers.BUYERS)
        for sc in scenarios:
            buyer = public_buyers.BUYERS[sc["buyer"]](sc, STORE, random.Random(sc["seed"]))
            seller = my_seller.Seller(STORE, POLICY)
            result = run_negotiation(seller, buyer, STORE, POLICY, sc["id"])
            log = result["transcript"]
            # the buyer's round-10 message (what the seller answers on round 10)
            b10 = [m for m in log if m["from"] == "buyer" and m.get("round") == 10]
            s10 = [m for m in log if m["from"] == "seller" and m.get("round") == 10]
            if not b10 or not s10:
                continue
            b10 = b10[0]
            if b10.get("type") not in ("counter", "request") or not b10.get("items"):
                continue
            floor_total = sum(my_seller.Seller(STORE, POLICY).floor(i["sku"]) * i["qty"] for i in b10["items"]
                              if i["sku"] in STORE)
            paid = sum(i["unit_price"] * i["qty"] for i in b10["items"] if "unit_price" in i)
            if floor_total <= 0:
                continue
            share = paid / floor_total
            # did the seller make an offer on round 10 (not already a deal/walk)?
            if s10[0]["type"] != "offer":
                continue
            closed = result["ended"] == "deal" and result["deal"] is not None
            # "closed" means a deal happened after the round-10 offer (buyer accepts on round 11)
            r11 = [m for m in log if m["from"] == "buyer" and m.get("round") == 11]
            closed_on_r10_offer = bool(r11) and r11[0].get("type") == "accept"
            rows.append({"seed": seed, "id": sc["id"], "buyer": sc["buyer"], "share": share,
                         "closed": closed_on_r10_offer, "ended": result["ended"]})
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", default="0-29")
    ap.add_argument("--n", type=int, default=210)
    args = ap.parse_args()
    a, b = (int(x) for x in args.seeds.split("-"))
    rows = run(range(a, b + 1), args.n)
    table = defaultdict(lambda: [0, 0])
    for r in rows:
        k = bucket(r["share"])
        table[k][0] += 1
        table[k][1] += r["closed"]
    print(f"round-10 offers analysed: {len(rows)} (seeds {a}-{b}, n={args.n} each)")
    print(f"{'share of floor':<18}{'offers':>8}{'closed':>8}{'close rate':>12}")
    for k in sorted(table, key=lambda s: float(s[1:].split(',')[0]) if s[0] == '[' else 9):
        n, c = table[k]
        print(f"{k:<18}{n:>8}{c:>8}{(c / n if n else 0):>12.2f}")


if __name__ == "__main__":
    main()
