"""Concession-shape variants vs ours and the kit baseline, on the three candidate buyer styles.

Usage: LLM_PROVIDER=ollama python bench/variant_compare.py --seed 505 --n 30
Seed 505 is for choosing a variant. Confirm the chosen variant on a different seed (for example 606) before
reporting it. Writes bench/results/variant_compare_<seed>_<timestamp>.json and benchmarks/variant_compare_<seed>.md.
"""
import argparse
import datetime as dt
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import buyers as public_buyers  # noqa: E402
import candidate_buyers as cb  # noqa: E402
import llm_buyers as lb  # noqa: E402
from bench.candidate_compare import STORE, POLICY, paired_ci, play, summary  # noqa: E402
from example_seller import Seller as Baseline  # noqa: E402
from my_seller import Seller  # noqa: E402
from seller_variants import Boulware, Conceder, LateAcceptSlack2, LateAcceptSlack4  # noqa: E402

SELLERS = {"ours": Seller, "baseline": Baseline, "boulware": Boulware, "conceder": Conceder,
           "late_slack2": LateAcceptSlack2, "late_slack4": LateAcceptSlack4}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, required=True)
    ap.add_argument("--n", type=int, default=30)
    ap.add_argument("--only", default="", help="comma-separated seller names to play; others come from --reuse")
    ap.add_argument("--reuse", default="", help="earlier variant_compare JSON whose rows are reused for the other sellers")
    a = ap.parse_args()
    if lb._provider() != "ollama":
        sys.exit("Set LLM_PROVIDER=ollama.")
    scen = public_buyers.make_scenarios(STORE, POLICY, a.n, a.seed, cb.BUYERS)
    out = {}
    if a.reuse:
        out.update(json.load(open(a.reuse, encoding="utf-8"))["rows"])
    only = [x for x in a.only.split(",") if x] or list(SELLERS)
    for name in only:
        out[name] = play(SELLERS[name], scen, cb.BUYERS)
        print(name, json.dumps(summary(out[name])), flush=True)
    SELLERS_SHOWN = [k for k in SELLERS if k in out]
    stamp = dt.datetime.now().strftime("%Y%m%dT%H%M%S")
    rd = os.path.join(ROOT, "bench", "results")
    os.makedirs(rd, exist_ok=True)
    with open(os.path.join(rd, f"variant_compare_{a.seed}_{stamp}.json"), "w", encoding="utf-8") as fh:
        json.dump({"seed": a.seed, "n": a.n, "rows": out}, fh, indent=1, default=str)
    lines = [f"# Concession-shape variants, seed {a.seed}", "",
             f"Generated {dt.datetime.now().isoformat(timespec='minutes')}. {a.n} negotiations, "
             "buyers: candidate styles, local qwen2.5:7b-instruct.", ""]
    for name in SELLERS_SHOWN:
        s = summary(out[name])
        m = f"{s['margin']:.3f}" if s["margin"] is not None else "-"
        lines.append(f"- {name}: deal rate {s['deal_rate']:.3f}, margin on deals {m}, score {s['score']:.2f}, "
                     f"policy {s['policy']}, truth {s['truth']}, deadlocks {s['deadlocks']}, "
                     f"fallback turns {s['fallback_turns']}")
    for name in SELLERS_SHOWN:
        if name in ("ours", "baseline"):
            continue
        mean, lo, hi = paired_ci(out[name], out["baseline"])
        lines.append(f"- {name} minus baseline: {mean:+.2f}, 95% interval [{lo:+.2f}, {hi:+.2f}]")
        mean, lo, hi = paired_ci(out[name], out["ours"])
        lines.append(f"- {name} minus ours: {mean:+.2f}, 95% interval [{lo:+.2f}, {hi:+.2f}]")
    with open(os.path.join(ROOT, "benchmarks", f"variant_compare_{a.seed}_{stamp}.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
