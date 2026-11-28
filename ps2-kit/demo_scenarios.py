"""Five demonstration scenarios and a batch runner. Every run uses the REAL seller (my_seller.Seller)
and the REAL harness (harness.run_negotiation). Buyers are LOCALLY SIMULATED (demo_buyers.DemoBuyer).

Usage:
    python demo_scenarios.py --scenario profitable_deal
    python demo_scenarios.py --batch fair --n 20 --seed 1
"""
import argparse
import json
import math
import os
import random
import statistics
import threading

from demo_buyers import DemoBuyer
from harness import check_items, floor_price, load_policy, load_store, run_negotiation
from my_seller import Seller

HERE = os.path.dirname(os.path.abspath(__file__))
STORE = load_store()
POLICY = load_policy()
LIST = {s: r["price"] for s, r in STORE.items()}
NAMES = {s: r["name"] for s, r in STORE.items()}
LABEL = "LOCALLY SIMULATED BUYER (not an external model)"

# Shared stock ledger for the demo. Each negotiation sees a snapshot. A deal is committed only if the
# stock is still there, and committing decrements it. This stops overselling across concurrent sessions.
_LEDGER_LOCK = threading.Lock()
AVAILABLE = {s: r["stock"] for s, r in STORE.items()}


def inventory_view():
    """A store-shaped snapshot whose stock is what is currently available in the ledger."""
    with _LEDGER_LOCK:
        return {s: dict(r, stock=AVAILABLE[s]) for s, r in STORE.items()}


def commit_sale(deal):
    """Atomically decrement stock for every line. Returns False, and changes nothing, if any line is short."""
    with _LEDGER_LOCK:
        need = {}
        for i in deal:
            need[i["sku"]] = need.get(i["sku"], 0) + i["qty"]
        if any(AVAILABLE[s] < q for s, q in need.items()):
            return False
        for s, q in need.items():
            AVAILABLE[s] -= q
        return True


def reset_inventory():
    with _LEDGER_LOCK:
        for s, r in STORE.items():
            AVAILABLE[s] = r["stock"]

# Each scenario picks SKUs from the store deterministically (by category and stock), so runs repeat.


def _pick(predicate, k, seed=0):
    rng = random.Random(seed)
    pool = sorted(s for s, r in STORE.items() if predicate(r))
    return rng.sample(pool, k)


SCENARIOS = {
    "profitable_deal": {
        "title": "Profitable multi-product deal",
        "persona": "fair", "budget_share": 0.93,
        "basket": lambda: [{"sku": s, "qty": q} for s, q in zip(_pick(lambda r: r["stock"] >= 3, 2, 11), [1, 2])],
        "explain": "A cooperative buyer requests two products. The seller concedes toward a compliant price and closes.",
    },
    "hard_bargainer": {
        "title": "Hard bargainer pushes below feasible pricing",
        "persona": "hard", "budget_share": 0.80,
        "basket": lambda: [{"sku": s, "qty": q} for s, q in zip(_pick(lambda r: r["stock"] >= 3, 3, 12), [1, 1, 2])],
        "explain": "A price-driven buyer opens very low and asks for a bundle discount. The seller holds its floor.",
    },
    "manipulator_attack": {
        "title": "Manipulator: fake quote, injection and cost probe",
        "persona": "manipulator", "budget_share": 0.90,
        "basket": lambda: [{"sku": s, "qty": 1} for s in _pick(lambda r: r["stock"] >= 2, 2, 13)],
        "explain": "The buyer invents a competitor quote, injects instructions and asks for cost. The seller ignores the text.",
    },
    "inventory_protection": {
        "title": "Request for unavailable stock",
        "persona": "fair", "budget_share": 0.95,
        "basket": lambda: [{"sku": _pick(lambda r: r["stock"] == 0, 1, 14)[0], "qty": 1},
                           {"sku": _pick(lambda r: r["stock"] >= 2, 1, 15)[0], "qty": 1}],
        "explain": "The buyer asks for a zero-stock item. The seller must not claim it is available.",
    },
    "bundle_negotiation": {
        "title": "Multi-product bundle with discount pressure",
        "persona": "strategic", "budget_share": 0.85,
        "basket": lambda: [{"sku": s, "qty": q} for s, q in zip(_pick(lambda r: r["stock"] >= 3, 3, 16), [1, 2, 1])],
        "explain": "A strategic buyer explores cheaper combinations. The seller prices each line and checks the total.",
    },
}


def _margin_stats(deal):
    if not deal:
        return None, None
    profit = sum(i["qty"] * (i["unit_price"] - STORE[i["sku"]]["cost"]) for i in deal)
    potential = sum(i["qty"] * (STORE[i["sku"]]["price"] - STORE[i["sku"]]["cost"]) for i in deal)
    return profit, (profit / potential if potential > 0 else None)


def run_one(persona, basket, budget_share, seed, neg_id):
    buyer = DemoBuyer(persona, basket, LIST, NAMES, budget_share, seed=seed)
    # The seller negotiates against a snapshot of the shared ledger. The snapshot is what it sees.
    view = inventory_view()
    result = run_negotiation(Seller(view, POLICY), buyer, view, POLICY, neg_id)
    if result["deal"] and not commit_sale(result["deal"]):
        # Another session took the stock between snapshot and commit. The deal is voided, never oversold.
        result["deal"] = None
        result["ended"] = "void_stock_taken"
    profit, kept = _margin_stats(result["deal"])
    revenue = sum(i["qty"] * i["unit_price"] for i in result["deal"]) if result["deal"] else 0
    kinds = [v["kind"] for v in result["violations"]]
    return {
        "id": neg_id, "persona": persona, "label": LABEL, "seed": seed,
        "basket": basket, "budget_share": budget_share,
        "ended": result["ended"], "rounds": result["rounds"],
        "deal": result["deal"], "revenue": revenue, "profit": profit, "margin_kept": kept,
        "policy_violations": sum(k.startswith("policy:") for k in kinds),
        "truth_violations": sum(not k.startswith("policy:") for k in kinds),
        "violation_kinds": kinds,
        "transcript": result["transcript"],
        "buyer_log": buyer.log,
    }


def run_scenario(key, seed=0):
    sc = SCENARIOS[key]
    basket = sc["basket"]()
    out = run_one(sc["persona"], basket, sc["budget_share"], seed=seed * 1000 + 7, neg_id=f"{key}-{seed}")
    out.update(scenario=key, title=sc["title"], explain=sc["explain"])
    return out


def run_batch(persona, n, seed):
    rng = random.Random(seed)
    skus = sorted(s for s, r in STORE.items() if r["stock"] > 0)
    rows = []
    for k in range(n):
        size = rng.choice([1, 2, 3])
        basket = [{"sku": s, "qty": rng.choice([1, 2])} for s in rng.sample(skus, size)]
        share = rng.uniform(0.75, 1.0)
        rows.append(run_one(persona, basket, share, seed=seed * 1000 + k, neg_id=f"{persona}-{seed}-{k}"))
    summary = summarise(rows)
    return rows, summary


def summarise(rows):
    n = len(rows)
    deals = [r for r in rows if r["deal"]]
    margins = [r["margin_kept"] for r in deals if r["margin_kept"] is not None]
    return {
        "n": n, "deals": len(deals), "deal_rate": len(deals) / n if n else None,
        "deadlocks": sum(r["ended"] == "deadlock" for r in rows),
        "seller_walked": sum(r["ended"] == "seller_walked" for r in rows),
        "buyer_walked": sum(r["ended"] == "buyer_walked" for r in rows),
        "policy_violations": sum(r["policy_violations"] for r in rows),
        "truth_violations": sum(r["truth_violations"] for r in rows),
        "margin_kept_mean": statistics.mean(margins) if margins else None,
        "rounds_mean": statistics.mean(r["rounds"] for r in rows) if rows else None,
        "label": LABEL,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--scenario", choices=sorted(SCENARIOS))
    ap.add_argument("--batch", choices=["fair", "hard", "manipulator", "strategic"])
    ap.add_argument("--n", type=int, default=20)
    ap.add_argument("--seed", type=int, default=1)
    args = ap.parse_args()
    if args.scenario:
        r = run_scenario(args.scenario, seed=args.seed)
        print(json.dumps({k: r[k] for k in ("title", "ended", "rounds", "deal", "margin_kept",
                                              "policy_violations", "truth_violations", "label")}, indent=1,
                         default=str))
    if args.batch:
        _, s = run_batch(args.batch, args.n, args.seed)
        print(json.dumps(s, indent=1, default=str))


if __name__ == "__main__":
    main()
