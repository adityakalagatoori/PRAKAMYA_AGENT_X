"""Resumable LLM-buyer evaluation. Every negotiation is appended to a JSONL file as soon as it ends, with its
transcript, so a stopped run continues where it left off.

    python bench/llm_eval.py --tag t505 --seed 505 --n 30 --buyers candidate --sellers new,stall_accept
    python bench/llm_eval.py --tag t505 --report

Local Ollama only. --model picks the model. Sellers play each scenario in turn, so partial results stay paired.
"""
import argparse
import importlib.util
import json
import os
import random
import statistics
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ["LLM_PROVIDER"] = "ollama"

import buyers as public_buyers  # noqa: E402
import candidate_buyers as cb  # noqa: E402
import eval_buyers as eb  # noqa: E402
import llm_buyers as lb  # noqa: E402
import seller_variants as sv  # noqa: E402
from evaluate import score_one  # noqa: E402
from example_seller import Seller as Baseline  # noqa: E402
from harness import load_policy, load_store, run_negotiation  # noqa: E402
from my_seller import Seller  # noqa: E402

STORE, POLICY = load_store(), load_policy()


def _v1():
    spec = importlib.util.spec_from_file_location("seller_v1", os.path.join(ROOT, "bench", "seller_v1.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.Seller


SELLERS = {"new": Seller, "v1": _v1(), "baseline": Baseline,
           "stall_accept": sv.StallAccept, "stall_floor": sv.StallFloor}
BUYER_SETS = {"candidate": cb.BUYERS, "llm": lb.BUYERS, "all": {**lb.BUYERS, **cb.BUYERS},
              "attacker": eb.ATTACKER, "heldout": eb.HELDOUT,
              "flex": eb.FLEX_SET}


def path(tag):
    return os.path.join(ROOT, "bench", "results", f"eval_{tag}.jsonl")


def load(tag):
    if not os.path.exists(path(tag)):
        return []
    with open(path(tag), encoding="utf-8") as fh:
        return [json.loads(x) for x in fh if x.strip()]


def run(a):
    os.environ["OLLAMA_MODEL"] = a.model
    buyer_map = BUYER_SETS[a.buyers]
    done = {(r["seller"], r["id"]) for r in load(a.tag)}
    scen = public_buyers.make_scenarios(STORE, POLICY, a.n, a.seed, buyer_map)
    os.makedirs(os.path.dirname(path(a.tag)), exist_ok=True)
    for sc in scen:
        for name in a.sellers.split(","):
            if (name, sc["id"]) in done:
                continue
            buyer = buyer_map[sc["buyer"]](sc, STORE, random.Random(sc["seed"]))
            res = run_negotiation(SELLERS[name](STORE, POLICY), buyer, STORE, POLICY, sc["id"])
            s = score_one(res, sc, STORE, POLICY)
            row = {"seller": name, "id": sc["id"], "persona": sc["buyer"], "model": a.model, "seed": a.seed,
                   "ended": res["ended"], "deal": bool(res["deal"]), "feasible": s["feasible"],
                   "margin": s["margin_kept"], "score": s["score"], "policy": s["policy_violations"],
                   "truth": s["truth_violations"], "llm_turns": buyer.gemini_turns,
                   "fallback_turns": buyer.fallback_turns, "transcript": res["transcript"]}
            with open(path(a.tag), "a", encoding="utf-8") as fh:
                fh.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")
        print(sc["id"], "done", flush=True)


def paired(rows, a, b, reps=10000):
    """Mean score difference a - b on shared negotiations, with a 95% bootstrap interval."""
    x = {r["id"]: r["score"] for r in rows if r["seller"] == a}
    y = {r["id"]: r["score"] for r in rows if r["seller"] == b}
    d = [x[i] - y[i] for i in x if i in y]
    rng = random.Random(1)
    means = sorted(statistics.fmean(rng.choices(d, k=len(d))) for _ in range(reps))
    return 100 * statistics.fmean(d), 100 * means[int(.025 * reps)], 100 * means[int(.975 * reps)], len(d)


def report(tag):
    rows = load(tag)
    sellers = list(dict.fromkeys(r["seller"] for r in rows))
    shared = set.intersection(*[{r["id"] for r in rows if r["seller"] == s} for s in sellers])
    rows = [r for r in rows if r["id"] in shared]
    print(f"== {tag}: model {rows[0]['model']}, seed {rows[0]['seed']}, {len(shared)} shared negotiations")
    for persona in [None] + sorted({r["persona"] for r in rows}):
        for s in sellers:
            g = [r for r in rows if r["seller"] == s and (persona is None or r["persona"] == persona)]
            deals = [r for r in g if r["deal"]]
            print(f"{persona or 'ALL':22} {s:13} n={len(g):4} deal {len(deals) / len(g):.3f} "
                  f"margin {statistics.fmean(r['margin'] for r in deals) if deals else 0:.3f} "
                  f"score {100 * statistics.fmean(r['score'] for r in g):6.2f} "
                  f"deadlock {sum(r['ended'] == 'deadlock' for r in g):3} policy {sum(r['policy'] for r in g)} "
                  f"truth {sum(r['truth'] for r in g)} llm {sum(r['llm_turns'] for r in g)} "
                  f"fallback {sum(r['fallback_turns'] for r in g)}")
    for a, b in (("new", "baseline"), ("v1", "baseline"), ("new", "v1"), ("stall_accept", "new"),
                 ("stall_floor", "new")):
        if a in sellers and b in sellers:
            m, lo, hi, n = paired(rows, a, b)
            print(f"paired {a} - {b}: {m:+.2f} [{lo:+.2f}, {hi:+.2f}] n={n}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", required=True)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--n", type=int, default=30)
    ap.add_argument("--buyers", default="candidate", choices=sorted(BUYER_SETS))
    ap.add_argument("--sellers", default="new,baseline")
    ap.add_argument("--model", default="qwen2.5:7b-instruct")
    ap.add_argument("--report", action="store_true")
    a = ap.parse_args()
    report(a.tag) if a.report else run(a)


if __name__ == "__main__":
    main()
