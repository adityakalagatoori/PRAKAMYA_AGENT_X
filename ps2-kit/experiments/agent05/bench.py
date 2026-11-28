"""Agent 05 benchmark runner. Imports evaluate.py/buyers.py/harness.py read-only and scores a seller file.

    python experiments/agent05/bench.py --seller experiments/agent05/candidate_a.py --seeds 0-9
Prints one JSON line per seed set with the aggregate, per-persona, and worst seed.
"""
import argparse, json, sys, statistics
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import evaluate as ev                      # noqa: E402
import buyers as pub                       # noqa: E402
from harness import load_store, load_policy, load_class, floor_price   # noqa: E402

STORE, POLICY = load_store(), load_policy()


def parse_seeds(spec):
    out = []
    for part in spec.split(","):
        a, _, b = part.partition("-")
        out += list(range(int(a), int(b or a) + 1))
    return out


def oracle_value(sc):
    """Analysis only (uses hidden reservation): the value an ideal seller would get by selling at the buyer's limit."""
    sellable = [(STORE[i["sku"]], min(i["qty"], STORE[i["sku"]]["stock"])) for i in sc["items"]]
    potential = sum(q * (r["price"] - r["cost"]) for r, q in sellable)
    top = sum(q * r["price"] for r, q in sellable)
    floor = sum(q * floor_price(r, POLICY) for r, q in sellable)
    if potential <= 0 or sc["reservation"] * top < floor:
        return 0.0
    return (sc["reservation"] * top - sum(q * r["cost"] for r, q in sellable)) / potential


def run_seed(seller_cls, seed, n=210):
    scen = pub.make_scenarios(STORE, POLICY, n, seed, pub.BUYERS)
    rows, _, _ = ev.run(seller_cls, scen, pub.BUYERS, STORE, POLICY, 1)
    by_id = {s["id"]: s for s in scen}
    for r in rows:
        r["oracle"] = oracle_value(by_id[r["id"]])
    return rows


def agg(rows):
    s = ev.summarise(rows)
    s["oracle_value"] = statistics.mean(r["oracle"] for r in rows)
    s["n_violating"] = sum(1 for r in rows if r["policy_violations"] or r["truth_violations"])
    s["per_persona"] = {}
    for name in pub.BUYERS:
        sub = [r for r in rows if r["buyer"] == name]
        t = ev.summarise(sub)
        s["per_persona"][name] = {"deal_rate": round(t["deal_rate"], 3), "margin": round(t["margin_kept"], 3),
                                  "score": round(t["score"], 1), "deadlocks": t["deadlocks"],
                                  "policy": t["policy"], "truth": t["truth"]}
    return s


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seller", required=True)
    ap.add_argument("--seeds", default="0-9")
    ap.add_argument("--label", default=None)
    ap.add_argument("--n", type=int, default=210)
    args = ap.parse_args()
    cls = load_class(args.seller, "Seller")
    seeds = parse_seeds(args.seeds)
    per_seed = {}
    all_rows = []
    for sd in seeds:
        rows = run_seed(cls, sd, args.n)
        all_rows += rows
        a = agg(rows)
        per_seed[sd] = {"score": round(a["score"], 2), "deal_rate": round(a["deal_rate"], 4),
                        "policy": a["policy"], "truth": a["truth"], "deadlocks": a["deadlocks"]}
    a = agg(all_rows)
    worst = min(per_seed, key=lambda k: per_seed[k]["score"])
    # pooled stats: per-seed mean score, its std, and the mean over seeds
    seed_scores = [per_seed[k]["score"] for k in seeds]
    out = {"label": args.label or args.seller, "seeds": args.seeds,
           "score_mean_over_seeds": round(statistics.mean(seed_scores), 2),
           "score_sd_over_seeds": round(statistics.pstdev(seed_scores), 2),
           "worst_seed": worst, "worst_score": per_seed[worst]["score"],
           "deal_rate": round(a["deal_rate"], 4), "feasible_deal_rate": round(a["feasible_deal_rate"], 4),
           "margin_kept": round(a["margin_kept"], 4), "oracle_margin_on_feasible": None,
           "policy_violations": a["policy"], "truth_violations": a["truth"],
           "negotiations_with_violation": a["n_violating"],
           "deadlocks": a["deadlocks"], "avg_rounds": round(a["rounds"], 3),
           "per_persona": a["per_persona"], "per_seed": per_seed}
    print(json.dumps(out))


if __name__ == "__main__":
    main()
