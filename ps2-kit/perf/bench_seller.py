"""Task A1: seller turn latency over public seeds (evaluate.py scenario generator, public buyers).

Runs 210 negotiations per seed for seeds 0..9 (2100 total) with my_seller.Seller and times every
respond() call with perf_counter. Writes perf/results/seller_latency.json. Read-only on ps2-kit.
"""
import json
import os
import random
import statistics
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
KIT = os.path.dirname(HERE)
sys.path.insert(0, KIT)

import buyers as public_buyers  # noqa: E402
from harness import load_policy, load_store, run_negotiation  # noqa: E402
from my_seller import Seller  # noqa: E402


class Timed:
    def __init__(self, seller):
        self.seller, self.times = seller, []

    def start(self, negotiation_id):
        self.seller.start(negotiation_id)

    def respond(self, message):
        t0 = time.perf_counter()
        try:
            return self.seller.respond(message)
        finally:
            self.times.append(time.perf_counter() - t0)


def pct(sorted_vals, p):
    return sorted_vals[min(len(sorted_vals) - 1, int(round(p * (len(sorted_vals) - 1))))]


def main():
    store, policy = load_store(), load_policy()
    times, neg_walls, n_neg, n_deal = [], [], 0, 0
    for seed in range(10):
        scen = public_buyers.make_scenarios(store, policy, 210, seed, public_buyers.BUYERS)
        for sc in scen:
            buyer = public_buyers.BUYERS[sc["buyer"]](sc, store, random.Random(sc["seed"]))
            t = Timed(Seller(store, policy))
            t0 = time.perf_counter()
            res = run_negotiation(t, buyer, store, policy, sc["id"])
            neg_walls.append(time.perf_counter() - t0)
            times += t.times
            n_neg += 1
            n_deal += bool(res["deal"])
    ts = sorted(times)
    ws = sorted(neg_walls)
    out = {
        "negotiations": n_neg, "deals": n_deal, "respond_calls": len(ts),
        "respond_us": {"mean": 1e6 * statistics.mean(ts), "p50": 1e6 * pct(ts, .50), "p95": 1e6 * pct(ts, .95),
                       "p99": 1e6 * pct(ts, .99), "max": 1e6 * ts[-1]},
        "negotiation_ms_harness": {"mean": 1e3 * statistics.mean(ws), "p50": 1e3 * pct(ws, .50),
                                   "p95": 1e3 * pct(ws, .95), "max": 1e3 * ws[-1]},
        "note": "respond() time only in respond_us; negotiation_ms_harness includes harness checks and buyer bot.",
    }
    os.makedirs(os.path.join(HERE, "results"), exist_ok=True)
    with open(os.path.join(HERE, "results", "seller_latency.json"), "w") as fh:
        json.dump(out, fh, indent=1)
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
