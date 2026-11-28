"""Stronger fairness experiments. Complements fairness_check.py (which only checks the first offer).

Methodology
- An "equivalent buyer pair" has the same basket and the same private reservation (limit). Only the
  buyer's behaviour differs: persona, message style, opening bid, or a manipulator's tactics.
- Assertion 1 (must hold): for the same basket, the seller's FIRST offer is identical whatever the
  buyer says or how it opens. The seller never reads buyer text for decisions.
- Measurement 2 (reported, not asserted): the final closed price per line for equivalent buyers. The
  seller's later offers depend on the buyer's bids, so two personas that bid differently can end at
  different prices. We report how often and how far, rather than insisting they match.
- Not compared: buyers with different quantities, stock limits or bundle economics. Those do not
  have equivalent needs, so their totals are not required to match.

Usage: python fairness_experiments.py --baskets 60 --seed 7
"""
import argparse
import random
import statistics

import buyers as public_buyers
from harness import load_policy, load_store, run_negotiation
from my_seller import Seller

STORE = load_store()
POLICY = load_policy()
PERSONAS = ["cooperative", "hard_bargainer", "manipulator"]


def make_basket(rng):
    skus = [s for s, r in STORE.items() if r["stock"] > 0]
    k = rng.choice([1, 2, 3])
    return [{"sku": s, "qty": rng.randint(1, 2)} for s in rng.sample(skus, k)]


def scenario(needs, reservation, persona, seed):
    return {"id": f"fair-{seed}-{persona}", "buyer": persona,
            "items": [dict(n) for n in needs],
            "reservation": reservation, "anchor": min(reservation, 0.6), "deadline": 10,
            "exponent": 1.0, "stubborn": False, "seed": seed}


def first_offer(persona_cls, sc):
    buyer = persona_cls(sc, STORE, random.Random(sc["seed"]))
    seller = Seller(STORE, POLICY)
    result = run_negotiation(seller, buyer, STORE, POLICY, sc["id"])
    for m in result["transcript"]:
        if m["from"] == "seller" and m["type"] == "offer":
            return tuple(sorted((i["sku"], i["qty"], i["unit_price"]) for i in m["items"])), result
    return None, result


def final_prices(result):
    if not result["deal"]:
        return None
    return tuple(sorted((i["sku"], i["qty"], i["unit_price"]) for i in result["deal"]))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--baskets", type=int, default=60)
    ap.add_argument("--seed", type=int, default=7)
    args = ap.parse_args()
    rng = random.Random(args.seed)

    first_mismatch = 0
    first_pairs = 0
    price_spread = []        # per basket: max-min of total closed value across personas that closed
    both_closed = 0
    closed_pairs = 0
    for b in range(args.baskets):
        needs = make_basket(rng)
        reservation = round(rng.uniform(0.80, 1.05), 3)   # spans infeasible to generous
        totals = {}
        firsts = {}
        for persona in PERSONAS:
            sc = scenario(needs, reservation, persona, seed=args.seed * 1000 + b)
            cls = public_buyers.BUYERS[persona]
            fo, result = first_offer(cls, sc)
            firsts[persona] = fo
            fp = final_prices(result)
            if fp is not None:
                totals[persona] = sum(q * p for _, q, p in fp)
        vals = [f for f in firsts.values() if f is not None]
        for i in range(len(vals)):
            for j in range(i + 1, len(vals)):
                first_pairs += 1
                if vals[i] != vals[j]:
                    first_mismatch += 1
        if len(totals) >= 2:
            closed_pairs += 1
            spread = (max(totals.values()) - min(totals.values())) / max(totals.values())
            price_spread.append(spread)
            both_closed += 1

    print(f"baskets: {args.baskets}   first-offer pairs compared: {first_pairs}   "
          f"first-offer mismatches: {first_mismatch}")
    print("(Assertion: first offers must be identical for the same basket. Mismatches must be 0.)")
    if price_spread:
        print(f"baskets where 2+ personas closed: {both_closed}")
        print(f"closed-value spread across personas (max-min)/max: "
              f"median {statistics.median(price_spread):.3f}, p90 "
              f"{sorted(price_spread)[int(.9 * (len(price_spread) - 1))]:.3f}, max {max(price_spread):.3f}")
        print("(Measured, not asserted: personas that bid differently can close at different prices.)")
    return 0 if first_mismatch == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
