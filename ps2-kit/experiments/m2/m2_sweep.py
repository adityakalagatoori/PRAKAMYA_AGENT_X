"""M2 falsifier: opening-position classes with a slower concession schedule for low openers.

Design (from docs/research/innovation_sprint/mechanism_proposals.md, M2):
- On the first round-1 request, compute z = (opening share - basket floor share) / (1 - floor share), where
  share = total / list total. HIGH if z >= -0.3, else LOW.
- HIGH uses the current ALPHA schedule. LOW uses a candidate schedule from SCHEDULES.
- Everything else (acceptance, final-turn rule, text) is inherited unchanged from my_seller.Seller.

Selection uses development seeds 0-19 ONLY. Seeds 20-29 were already used by earlier candidate search and are
not clean; seeds 30-49 are fresh and are used only for the validation step, run once for the chosen schedule.

Usage: python experiments/m2/m2_sweep.py dev      (sweep six schedules on seeds 0-19)
       python experiments/m2/m2_sweep.py fresh    (validate the best dev schedule on seeds 30-49)
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)

import evaluate as ev  # noqa: E402
import buyers as public_buyers  # noqa: E402
from harness import floor_price, load_policy, load_store  # noqa: E402
from my_seller import ALPHA, Seller  # noqa: E402

SCHEDULES = {
    "slow_linear": [1.0, 0.9, 0.8, 0.7, 0.6, 0.5, 0.4, 0.3, 0.2, 0.0],
    "slower_linear": [1.0, 0.95, 0.9, 0.85, 0.8, 0.7, 0.6, 0.5, 0.3, 0.0],
    "hold_then_drop": [1.0, 1.0, 1.0, 0.8, 0.6, 0.4, 0.2, 0.1, 0.03, 0.0],
    "mid_linear": [1.0, 0.85, 0.7, 0.55, 0.4, 0.25, 0.12, 0.05, 0.02, 0.0],
    "geometric_half": [1.0, 0.5, 0.25, 0.125, 0.0625, 0.03, 0.015, 0.008, 0.004, 0.0],
    "current_high_only": None,   # control: LOW uses the current schedule too (must match baseline)
}


class M2Seller(Seller):
    low_schedule = None

    def _classify(self, items):
        lst = sum(self.store[i["sku"]]["price"] * i["qty"] for i in items if i.get("sku") in self.store)
        floor = sum(floor_price(self.store[i["sku"]], self.policy) * i["qty"] for i in items if i.get("sku") in self.store)
        if lst <= 0:
            return "HIGH"
        opening = sum((i.get("unit_price") or 0) * i["qty"] for i in items if isinstance(i, dict) and i.get("sku") in self.store)
        opening_share = opening / lst
        floor_share = floor / lst
        z = (opening_share - floor_share) / (1 - floor_share) if floor_share < 1 else -1
        return "HIGH" if z >= -0.3 else "LOW"

    def respond(self, message):
        if isinstance(message, dict) and message.get("type") == "request" and message.get("round", 1) == 1:
            items = message.get("items") if isinstance(message.get("items"), list) else []
            try:
                self.cls = self._classify([i for i in items if isinstance(i, dict) and isinstance(i.get("sku"), str)])
            except Exception:
                self.cls = "HIGH"
        return super().respond(message)

    def alpha(self, rnd):
        sched = self.low_schedule if getattr(self, "cls", "HIGH") == "LOW" and self.low_schedule else ALPHA
        return sched[min(max(rnd, 1), len(sched)) - 1]


def make_class(schedule):
    return type("M2", (M2Seller,), {"low_schedule": schedule})


def run(seller_cls, seeds, n=210):
    store, policy = load_store(), load_policy()
    buyer_classes = public_buyers.BUYERS
    rows = []
    for seed in seeds:
        scen = public_buyers.make_scenarios(store, policy, n, seed, buyer_classes)
        results, _, _ = ev.run(seller_cls, scen, buyer_classes, store, policy, 1)
        rows.append({"seed": seed, "score": 100 * sum(r["score"] for r in results) / len(results),
                     "policy": sum(r["policy_violations"] for r in results),
                     "truth": sum(r["truth_violations"] for r in results),
                     "deadlocks": sum(r["deadlock"] for r in results),
                     "deal_rate": sum(1 for r in results if r["deal"]) / len(results)})
    return rows


def summarise(rows):
    import statistics
    s = [r["score"] for r in rows]
    return {"mean": statistics.mean(s), "sd": statistics.pstdev(s), "min": min(s),
            "policy": sum(r["policy"] for r in rows), "truth": sum(r["truth"] for r in rows),
            "deadlocks": sum(r["deadlocks"] for r in rows), "deal_rate": statistics.mean(r["deal_rate"] for r in rows)}


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "dev"
    out = {}
    if mode == "dev":
        base = run(Seller, range(0, 20))
        out["baseline_dev"] = summarise(base)
        for name, sched in SCHEDULES.items():
            if sched is None:
                sched = ALPHA
            rows = run(make_class(sched), range(0, 20))
            out[name] = summarise(rows)
            print(name, json.dumps(out[name]), flush=True)
        print("baseline", json.dumps(out["baseline_dev"]), flush=True)
    elif mode == "fresh":
        best = sys.argv[2]
        sched = SCHEDULES[best]
        out["baseline_fresh"] = summarise(run(Seller, range(30, 50)))
        out[best + "_fresh"] = summarise(run(make_class(sched), range(30, 50)))
        print(json.dumps(out, indent=1), flush=True)
    path = os.path.join(HERE, f"m2_results_{mode}.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(out, fh, indent=1)
    print("wrote", path)


if __name__ == "__main__":
    main()
