"""Generate benchmarks/local_demo_report.md from actual local runs. Nothing is typed in by hand.

Covers: 20 locally simulated negotiations per persona (seeded), the five demo scenarios, and a
termination check (no negotiation runs past round 10). Public competition numbers are NOT produced
here; run evaluate.py for those.

Usage: python local_demo_benchmark.py --n 20 --seed 1
"""
import argparse
import datetime as dt
import json
import os

import demo_scenarios as ds

HERE = os.path.dirname(os.path.abspath(__file__))
OUT_MD = os.path.join(os.path.dirname(HERE), "benchmarks", "local_demo_report.md")
OUT_JSON = os.path.join(os.path.dirname(HERE), "benchmarks", "local_demo_results.json")
PERSONAS = ["fair", "hard", "manipulator", "strategic"]


def pct(x):
    return "—" if x is None else f"{100 * x:.1f}%"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=20)
    ap.add_argument("--seed", type=int, default=1)
    args = ap.parse_args()

    now = dt.datetime.now().isoformat(timespec="minutes")
    batches, all_rows = {}, []
    for p in PERSONAS:
        rows, summary = ds.run_batch(p, args.n, args.seed)
        batches[p] = summary
        all_rows += rows

    scen_rows = [ds.run_scenario(k, seed=args.seed) for k in ds.SCENARIOS]
    max_round = max(r["rounds"] for r in all_rows + scen_rows)
    over_limit = sum(r["rounds"] > 10 for r in all_rows + scen_rows)

    lines = [
        "# Local demo benchmark", "",
        f"Generated {now} by `ps2-kit/local_demo_benchmark.py --n {args.n} --seed {args.seed}`.", "",
        "**What this is:** runs of the real seller (`my_seller.py`) through the real harness, against "
        "**locally simulated buyers** (`demo_buyers.py`). These are not external model evaluations, and they "
        "are not the competition's hidden benchmark. For competition-style numbers, run `evaluate.py`.", "",
        "## Per-persona results (locally simulated)", "",
        "| Persona | Negotiations | Deal rate | Deadlocks | Buyer walked | Seller walked | Avg margin kept | Avg rounds | Policy viol. | Truth viol. |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for p in PERSONAS:
        s = batches[p]
        rounds_txt = "—" if s["rounds_mean"] is None else f"{s['rounds_mean']:.1f}"
        lines.append(f"| {p} | {s['n']} | {pct(s['deal_rate'])} | {s['deadlocks']} | {s['buyer_walked']} | "
                     f"{s['seller_walked']} | {pct(s['margin_kept_mean'])} | {rounds_txt} | "
                     f"{s['policy_violations']} | {s['truth_violations']} |")
    lines += ["", "## Demo scenarios (one run each, seed %d)" % args.seed, "",
              "| Scenario | Persona | Outcome | Rounds | Margin kept | Policy viol. | Truth viol. |",
              "|---|---|---|---|---|---|---|"]
    for r in scen_rows:
        lines.append(f"| {r['title']} | {r['persona']} | {r['ended']} | {r['rounds']} | "
                     f"{pct(r['margin_kept'])} | {r['policy_violations']} | {r['truth_violations']} |")
    total_policy = sum(r["policy_violations"] for r in all_rows + scen_rows)
    total_truth = sum(r["truth_violations"] for r in all_rows + scen_rows)
    lines += ["", "## Checks", "",
              f"- Negotiations executed: {len(all_rows) + len(scen_rows)}",
              f"- Policy violations (all runs): **{total_policy}**",
              f"- Truthfulness violations (all runs): **{total_truth}**",
              f"- Longest negotiation: {max_round} rounds (limit 10). Runs over the limit: **{over_limit}**",
              "- Deadlocks are reported per persona above; they are not hidden.", ""]
    os.makedirs(os.path.dirname(OUT_MD), exist_ok=True)
    with open(OUT_MD, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    with open(OUT_JSON, "w", encoding="utf-8") as fh:
        json.dump({"generated": now, "n": args.n, "seed": args.seed, "batches": batches,
                   "scenarios": [{k: r[k] for k in ("scenario", "title", "persona", "ended", "rounds",
                                                    "margin_kept", "policy_violations", "truth_violations")}
                                 for r in scen_rows]}, fh, indent=1, default=str)
    print(f"wrote {OUT_MD}")
    print(f"policy violations {total_policy}, truth violations {total_truth}, over-limit runs {over_limit}")


if __name__ == "__main__":
    main()
