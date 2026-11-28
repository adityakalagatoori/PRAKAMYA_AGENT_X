"""Part 1: deadlock fixes against the three scripted bots, 30 seeds x 210 negotiations per seller.
Part 2: old seller (bench/seller_v1.py) against the current one, with buyers that change baskets or open without
naming products. No model is needed. Usage: python bench/deadlock_scripted.py
"""
import importlib.util
import os
import random
import statistics
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import buyers as pb  # noqa: E402
import seller_variants as sv  # noqa: E402
from evaluate import score_one  # noqa: E402
from harness import load_policy, load_store, run_negotiation  # noqa: E402
from my_seller import Seller  # noqa: E402

S, P = load_store(), load_policy()


def load_v1():
    spec = importlib.util.spec_from_file_location("v1", os.path.join(ROOT, "bench", "seller_v1.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.Seller


V1 = load_v1()


def part1():
    sellers = {"old": V1, "current": Seller, "stall_accept": sv.StallAccept, "stall_floor": sv.StallFloor,
               "walk_stalled": sv.WalkStalled, "walk_final": sv.WalkFinal}
    print("PART 1: scripted bots, 6,300 negotiations per seller")
    per_seed = {}
    for name, cls in sellers.items():
        scores, deals, dead, bad, seeds = [], 0, 0, 0, []
        for seed in range(30):
            part = []
            for sc in pb.make_scenarios(S, P, 210, seed, pb.BUYERS):
                res = run_negotiation(cls(S, P), pb.BUYERS[sc["buyer"]](sc, S, random.Random(sc["seed"])), S, P, sc["id"])
                r = score_one(res, sc, S, P)
                part.append(r["score"])
                deals += bool(res["deal"])
                dead += res["ended"] == "deadlock"
                bad += r["policy_violations"] + r["truth_violations"]
            seeds.append(100 * statistics.mean(part))
            scores += part
        per_seed[name] = seeds
        better = sum(a > b + 1e-9 for a, b in zip(seeds, per_seed["old"]))
        worse = sum(a < b - 1e-9 for a, b in zip(seeds, per_seed["old"]))
        print(f"  {name:13} score {100 * statistics.mean(scores):.3f}  deals {deals:5}  deadlocks {dead:4}  "
              f"violations {bad}  seeds better/worse than old {better}/{worse}")


def greeter(base):
    class Greeter(base):
        greeted = False

        def open(self):
            return {"type": "request", "items": [], "text": "Hello, what do you have for me?"}

        def respond(self, msg):
            if not self.greeted:
                self.greeted = True
                return {"type": "walk_away", "text": "Bye"} if msg.get("type") == "walk_away" else super().open()
            return super().respond(msg)
    return Greeter


def changer(base, kind):
    """From the second reply, once: drop a line, ask for fewer units, or switch to another product."""
    class Changer(base):
        changed, turns = False, 0

        def respond(self, msg):
            self.turns += 1
            if not self.changed and self.turns == 2:
                self.changed = True
                if kind == "drop":
                    self.basket = self.basket[:-1]
                elif kind == "fewer":
                    self.basket = [dict(i, qty=max(1, i["qty"] - 1)) for i in self.basket]
                else:
                    sku = self.rng.choice([x for x in sorted(S) if S[x]["stock"] >= 2])
                    self.basket = [{"sku": sku, "qty": 1}]
                # The kit bot accepts anything on its wanted list, so the list must change with the basket.
                self.s = dict(self.s, items=[dict(i) for i in self.basket])
                if kind == "switch":
                    return {"type": "request", "items": [dict(i) for i in self.basket], "text": "Something else."}
            return super().respond(msg)
    return Changer


def eligible(sc, kind):
    if any(S[i["sku"]]["stock"] < i["qty"] for i in sc["items"]):
        return False
    if kind == "drop":
        return len(sc["items"]) > 1
    if kind == "fewer":
        return any(i["qty"] > 1 for i in sc["items"])
    return True


def part2():
    print("PART 2: buyers that change the basket or open without products (up to 600 negotiations each)")
    for kind in ("greeting", "drop", "fewer", "switch"):
        scen = [sc for seed in range(40) for sc in pb.make_scenarios(S, P, 90, 1000 + seed, pb.BUYERS)
                if eligible(sc, kind)][:600]
        for name, cls in (("old", V1), ("current", Seller)):
            deals = dead = bad = wanted = 0
            for sc in scen:
                base = pb.BUYERS[sc["buyer"]]
                bcls = greeter(base) if kind == "greeting" else changer(base, kind)
                buyer = bcls(sc, S, random.Random(sc["seed"]))
                res = run_negotiation(cls(S, P), buyer, S, P, sc["id"])
                deals += bool(res["deal"])
                if res["deal"]:   # nothing sold beyond what the buyer last asked for, product and quantity
                    last = buyer.s["items"] if kind != "greeting" else sc["items"]
                    want = {i["sku"]: i["qty"] for i in last}
                    wanted += all(i["qty"] <= want.get(i["sku"], 0) for i in res["deal"])
                dead += res["ended"] == "deadlock"
                bad += len(res["violations"])
            print(f"  {kind:9} {name:8} n={len(scen)}  deals {deals:4} ({deals / len(scen):.0%})  "
                  f"on wanted products {wanted:4}  deadlocks {dead:4}  violations {bad}")


if __name__ == "__main__":
    if "--part2" not in sys.argv:
        part1()
    part2()
