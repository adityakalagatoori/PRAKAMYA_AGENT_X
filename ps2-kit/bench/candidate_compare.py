"""Our seller vs the kit baseline, against the three candidate buyer styles (candidate_buyers.py).

Fresh seed (404), not used for any tuning. Both sellers see the same scenarios and the same buyer seeds.
Reports, per style: deal rate, score, violations, deadlocks, fallback turns, and the paired score difference
(ours minus baseline) with a 95% bootstrap interval over negotiations.

Usage: LLM_PROVIDER=ollama python bench/candidate_compare.py [--n 30]
Writes bench/results/candidate_compare_<timestamp>.json and benchmarks/candidate_buyer_comparison.md.
"""
import argparse
import datetime as dt
import json
import os
import random
import statistics
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import buyers as public_buyers  # noqa: E402
import candidate_buyers as cb  # noqa: E402
import llm_buyers as lb  # noqa: E402
from evaluate import score_one  # noqa: E402
from example_seller import Seller as Baseline  # noqa: E402
from harness import load_policy, load_store, run_negotiation  # noqa: E402
from my_seller import Seller  # noqa: E402

STORE, POLICY = load_store(), load_policy()
SEED = 404


def play(seller_cls, scenarios, buyer_map):
    rows = []
    for sc in scenarios:
        buyer = buyer_map[sc["buyer"]](sc, STORE, random.Random(sc["seed"]))
        res = run_negotiation(seller_cls(STORE, POLICY), buyer, STORE, POLICY, sc["id"])
        s = score_one(res, sc, STORE, POLICY)
        rows.append({"id": sc["id"], "persona": sc["buyer"], "ended": res["ended"], "deal": bool(res["deal"]),
                     "feasible": s["feasible"], "margin": s["margin_kept"], "score": s["score"],
                     "policy": s["policy_violations"], "truth": s["truth_violations"],
                     "llm_turns": buyer.gemini_turns, "fallback_turns": buyer.fallback_turns})
    return rows


def summary(rows):
    n = len(rows)
    deals = [r for r in rows if r["deal"]]
    return {"n": n, "deal_rate": len(deals) / n,
            "margin": statistics.mean(r["margin"] for r in deals) if deals else None,
            "score": 100 * statistics.mean(r["score"] for r in rows),
            "policy": sum(r["policy"] for r in rows), "truth": sum(r["truth"] for r in rows),
            "deadlocks": sum(r["ended"] == "deadlock" for r in rows),
            "fallback_turns": sum(r["fallback_turns"] for r in rows),
            "llm_turns": sum(r["llm_turns"] for r in rows)}


def paired_ci(ours, base, reps=10000, seed=20261124):
    """Mean per-negotiation score difference (ours minus baseline), 95% percentile bootstrap."""
    d = [a["score"] - b["score"] for a, b in zip(ours, base)]
    rng = random.Random(seed)
    means = sorted(statistics.mean(rng.choice(d) for _ in d) for _ in range(reps))
    return 100 * statistics.mean(d), 100 * means[int(0.025 * reps)], 100 * means[int(0.975 * reps)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=30)
    a = ap.parse_args()
    if lb._provider() != "ollama":
        sys.exit("Set LLM_PROVIDER=ollama. This comparison is for the local LLM buyers only.")
    scen = public_buyers.make_scenarios(STORE, POLICY, a.n, SEED, cb.BUYERS)
    out, lines = {}, []
    for name, cls in (("ours", Seller), ("baseline", Baseline)):
        out[name] = play(cls, scen, cb.BUYERS)
        print(name, json.dumps(summary(out[name])), flush=True)
    mean, lo, hi = paired_ci(out["ours"], out["baseline"])
    stamp = dt.datetime.now().strftime("%Y%m%dT%H%M%S")
    rd = os.path.join(ROOT, "bench", "results")
    os.makedirs(rd, exist_ok=True)
    with open(os.path.join(rd, f"candidate_compare_{stamp}.json"), "w", encoding="utf-8") as fh:
        json.dump({"seed": SEED, "n": a.n, "rows": out}, fh, indent=1, default=str)
    lines += ["# Seller comparison under candidate buyer styles", "",
              f"Generated {dt.datetime.now().isoformat(timespec='minutes')} by `bench/candidate_compare.py`. "
              f"Seed {SEED}, {a.n} negotiations, buyers: local qwen2.5:7b-instruct through Ollama. "
              "Fallback turns must be 0 for a result to count as an LLM result.", ""]
    for style in cb.BUYERS:
        for name in ("ours", "baseline"):
            rows = [r for r in out[name] if r["persona"] == style]
            s = summary(rows)
            m = f"{s['margin']:.3f}" if s["margin"] is not None else "-"
            lines.append(f"- {style} / {name}: n={s['n']}, deal rate {s['deal_rate']:.3f}, margin on deals {m}, "
                         f"score {s['score']:.2f}, policy {s['policy']}, truth {s['truth']}, "
                         f"deadlocks {s['deadlocks']}, fallback turns {s['fallback_turns']}")
    s_all_ours, s_all_base = summary(out["ours"]), summary(out["baseline"])
    lines += ["", f"All styles: ours {s_all_ours['score']:.2f} vs baseline {s_all_base['score']:.2f}. "
              f"Paired difference {mean:+.2f} points, 95% bootstrap interval [{lo:+.2f}, {hi:+.2f}]."]
    with open(os.path.join(ROOT, "benchmarks", "candidate_buyer_comparison.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
