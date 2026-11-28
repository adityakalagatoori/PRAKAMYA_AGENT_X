"""Task B1: can two negotiations each be offered / sell the last unit of a SKU?

Uses the REAL Seller (my_seller.Seller) and REAL harness (harness.run_negotiation). Only the buyer is
scripted: it opens with a request for 1 unit at list price and accepts whatever is offered (the seller
accepts the bid on turn 1). Stock for S001 is set to 1 in a private copy of the store. Two Seller
instances share that one store dict, as the server does with ds.STORE.

Test 1 (concurrent): two negotiations on two threads, released together by a barrier, repeated 500 times.
Test 2 (sequential): N negotiations one after another against the same store, after the first deal.
"""
import json
import os
import sys
import threading
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
KIT = os.path.dirname(HERE)
sys.path.insert(0, KIT)

from harness import load_policy, load_store, run_negotiation  # noqa: E402
from my_seller import Seller  # noqa: E402

SKU = "S001"


class ScriptedBuyer:
    def __init__(self, store):
        self.row = store[SKU]

    def open(self):
        return {"type": "request", "items": [{"sku": SKU, "qty": 1, "unit_price": self.row["price"]}],
                "text": "I'd like one at list price."}

    def respond(self, msg):  # never reached: the seller accepts on turn 1
        return {"type": "walk_away", "text": ""}


def one(seller, store, policy, nid):
    return run_negotiation(seller, ScriptedBuyer(store), store, policy, nid)


def main():
    base_store, policy = load_store(), load_policy()
    assert base_store[SKU]["stock"] == 1, "test assumes S001 has exactly one unit in store.csv"
    result = {"sku": SKU, "stock_in_store_csv": base_store[SKU]["stock"]}

    # Test 1: concurrent, two threads
    trials, oversold, both_deal, dist = 500, 0, 0, {}
    for t in range(trials):
        store = {k: dict(v) for k, v in base_store.items()}   # private copy, stock 1
        barrier = threading.Barrier(2)
        out = [None, None]

        def worker(i):
            s = Seller(store, policy)
            s.start(f"c{t}-{i}")
            barrier.wait()
            out[i] = one(s, store, policy, f"c{t}-{i}")

        ths = [threading.Thread(target=worker, args=(i,)) for i in range(2)]
        [th.start() for th in ths]
        [th.join() for th in ths]
        deals = [o["deal"] for o in out if o["deal"]]
        units = sum(i["qty"] for d in deals for i in d if i["sku"] == SKU)
        dist[units] = dist.get(units, 0) + 1
        if units > base_store[SKU]["stock"]:
            oversold += 1
        if len(deals) == 2:
            both_deal += 1
    result["concurrent_2_threads"] = {"trials": trials, "trials_units_sold_gt_stock": oversold,
                                      "trials_both_negotiations_closed": both_deal,
                                      "histogram_units_sold_in_trial": dist}

    # Test 2: sequential, same store, five buyers in a row
    store = {k: dict(v) for k, v in base_store.items()}
    seq = []
    for i in range(5):
        r = one(Seller(store, policy), store, policy, f"s-{i}")
        seq.append({"deal": bool(r["deal"]), "stock_seen_by_seller_after": store[SKU]["stock"]})
    result["sequential_5_buyers"] = seq
    result["units_sold_sequential"] = sum(1 for x in seq if x["deal"])

    # Test 3: thread pool of 8 workers over 400 negotiations on one shared store (the evaluate.py --workers path)
    store = {k: dict(v) for k, v in base_store.items()}
    sellers = {}

    def play(i):
        tid = threading.get_ident()
        if tid not in sellers:
            sellers[tid] = Seller(store, policy)
        return one(sellers[tid], store, policy, f"p{i}")

    with ThreadPoolExecutor(8) as pool:
        res = list(pool.map(play, range(400)))
    result["pool8_400_negotiations_same_store"] = {"deals": sum(bool(r["deal"]) for r in res),
                                                    "units_sold_of_S001": sum(i["qty"] for r in res if r["deal"]
                                                                              for i in r["deal"] if i["sku"] == SKU),
                                                    "stock_available": base_store[SKU]["stock"]}
    os.makedirs(os.path.join(HERE, "results"), exist_ok=True)
    with open(os.path.join(HERE, "results", "concurrency.json"), "w") as fh:
        json.dump(result, fh, indent=1)
    print(json.dumps(result, indent=1))


if __name__ == "__main__":
    main()
