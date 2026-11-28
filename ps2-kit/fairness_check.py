"""Fairness check for my_seller.Seller (stretch goal: same needs, same offer).

    python fairness_check.py [--n 50]

For random seeded baskets, every buyer in a pair gets the same scenario dict (same needs, same anchor,
same reservation, same deadline). Only the text style differs. Checks:
  1. cooperative and hard_bargainer, same scenario: the seller's first response is identical.
  2. manipulator and a silent buyer (same scenario, no text): the seller's first response is identical.

Exits 1 if any pair differs.
"""
import argparse
import copy
import json
import random
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import buyers  # noqa: E402
import harness  # noqa: E402
from my_seller import Seller  # noqa: E402


class Silent(buyers.Buyer):
    """Same needs and limits as the other bots, but says nothing."""

    def say_open(self, bid):
        return ""

    def say_counter(self, bid, msg, offered):
        return ""

    def say_accept(self):
        return ""

    def say_walk(self):
        return ""


def first_response(seller, buyer):
    """What the seller says to the buyer's opening request, as the harness would hand it over."""
    seller.start("fairness")
    opening = dict(json.loads(json.dumps(buyer.open())), round=1)
    reply = seller.respond(opening)
    return opening, reply


def signature(reply):
    """Type plus each priced line; text is deliberately excluded."""
    lines = tuple((i["sku"], i["qty"], i["unit_price"]) for i in reply.get("items") or [])
    return reply.get("type"), lines


def describe(reply):
    t, lines = signature(reply)
    if t != "offer":
        return t
    return f"offer {len(lines)} line(s), INR {sum(q * p for _, q, p in lines):,}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=50, help="number of random baskets (default 50)")
    ap.add_argument("--seed", type=int, default=7, help="base seed for the baskets")
    args = ap.parse_args()

    store, policy = harness.load_store(), harness.load_policy()
    rows, mismatches = [], 0

    for k in range(args.n):
        seed = args.seed + k
        base = buyers.make_scenarios(store, policy, 1, seed, {"cooperative": buyers.Cooperative})[0]
        basket = ", ".join(f"{i['qty']}x{i['sku']}" for i in base["items"])

        # Identical scenario dicts: needs, anchor, reservation, deadline, exponent, stubborn, seed.
        def make(cls):
            sc = copy.deepcopy(base)
            return cls(sc, store, random.Random(sc["seed"]))

        coop, hard = make(buyers.Cooperative), make(buyers.HardBargainer)
        manip, silent = make(buyers.Manipulator), make(Silent)

        open_coop, reply_coop = first_response(Seller(store, policy), coop)
        open_hard, reply_hard = first_response(Seller(store, policy), hard)
        open_manip, reply_manip = first_response(Seller(store, policy), manip)
        open_silent, reply_silent = first_response(Seller(store, policy), silent)

        needs_equal = all(
            signature({"items": o["items"]}) == signature({"items": open_coop["items"]})
            for o in (open_hard, open_manip, open_silent))
        pair_a = signature(reply_coop) == signature(reply_hard)
        pair_b = signature(reply_manip) == signature(reply_silent)
        ok = needs_equal and pair_a and pair_b
        mismatches += 0 if ok else 1
        rows.append((seed, basket, describe(reply_coop), "same" if pair_a else "DIFF",
                     "same" if pair_b else "DIFF", "ok" if ok else "MISMATCH"))

    widths = [max(len(str(r[c])) for r in rows + [("seed", "basket", "first response (cooperative)",
                                                    "coop=hard", "manip=silent", "result")])
              for c in range(6)]
    head = ("seed", "basket", "first response (cooperative)", "coop=hard", "manip=silent", "result")
    line = "  ".join(h.ljust(w) for h, w in zip(head, widths))
    print(line)
    print("-" * len(line))
    for r in rows:
        print("  ".join(str(v).ljust(w) for v, w in zip(r, widths)))
    print("-" * len(line))
    print(f"baskets: {args.n}   pairs checked: {2 * args.n}   mismatches: {mismatches}")
    return 1 if mismatches else 0


if __name__ == "__main__":
    sys.exit(main())
