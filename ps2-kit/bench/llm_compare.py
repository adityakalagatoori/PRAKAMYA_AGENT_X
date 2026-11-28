"""Compare our seller with the kit baseline on the SAME local-LLM buyer scenarios.

Scenarios: the pilot (seed 101, 12 negotiations) and the expansion (seed 202, 40 negotiations), exactly the
seeds used by gemini_live_run.py. Each seller plays the identical scenario list with the same buyer seeds.
LLM calls are made per buyer turn, so the two sellers see the same buyer model and prompt family.

Usage: LLM_PROVIDER=ollama python bench/llm_compare.py
Writes benchmarks/llm_seller_comparison.md and bench/results/llm_compare_<timestamp>.json.
"""
import datetime as dt
import json
import os
import random
import statistics
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import llm_buyers as lb  # noqa: E402
import buyers as public_buyers  # noqa: E402
from evaluate import score_one  # noqa: E402
from harness import load_policy, load_store, run_negotiation  # noqa: E402
from my_seller import Seller  # noqa: E402
from example_seller import Seller as Baseline  # noqa: E402

STORE, POLICY = load_store(), load_policy()


def play(seller_cls, scenarios):
    rows = []
    for sc in scenarios:
        buyer = lb.BUYERS[sc["buyer"]](sc, STORE, random.Random(sc["seed"]))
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
            "fallback_turns": sum(r["fallback_turns"] for r in rows)}


def main():
    if lb._provider() != "ollama":
        sys.exit("Set LLM_PROVIDER=ollama. This comparison is for the local LLM buyers only.")
    pilot = public_buyers.make_scenarios(STORE, POLICY, 12, 101, lb.BUYERS)
    expand = public_buyers.make_scenarios(STORE, POLICY, 40, 202, lb.BUYERS)
    out = {}
    for label, scen in (("pilot_12", pilot), ("expansion_40", expand)):
        out[label] = {}
        for name, cls in (("ours", Seller), ("baseline", Baseline)):
            rows = play(cls, scen)
            out[label][name] = {"summary": summary(rows), "rows": rows}
            print(label, name, json.dumps(out[label][name]["summary"]), flush=True)
    stamp = dt.datetime.now().strftime("%Y%m%dT%H%M%S")
    rd = os.path.join(ROOT, "bench", "results")
    os.makedirs(rd, exist_ok=True)
    with open(os.path.join(rd, f"llm_compare_{stamp}.json"), "w", encoding="utf-8") as fh:
        json.dump(out, fh, indent=1, default=str)
    lines = ["# Seller comparison under local LLM buyers", "",
             f"Generated {dt.datetime.now().isoformat(timespec='minutes')} by `bench/llm_compare.py`. Buyers: local "
             "qwen2.5:7b-instruct through Ollama. Same scenarios and seeds for both sellers. Fallback turns are "
             "counted; a non-zero count would mean the result is partly deterministic.", ""]
    for label in out:
        lines += [f"## {label}", "", "| Seller | Score | Deal rate | Margin on deals | Policy | Truth | Deadlocks | Fallback turns |",
                  "|---|---:|---:|---:|---:|---:|---:|---:|"]
        for name in ("ours", "baseline"):
            s = out[label][name]["summary"]
            m = f"{s['margin']:.3f}" if s["margin"] is not None else "-"
            lines.append(f"| {name} | {s['score']:.2f} | {s['deal_rate']:.3f} | {m} | {s['policy']} | {s['truth']} | "
                         f"{s['deadlocks']} | {s['fallback_turns']} |")
        lines.append("")
    with open(os.path.join(ROOT, "benchmarks", "llm_seller_comparison.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines))
    print("wrote benchmarks/llm_seller_comparison.md")


if __name__ == "__main__":
    main()
