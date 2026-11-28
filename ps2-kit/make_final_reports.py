"""Regenerate benchmarks/final_public_benchmark_report.md and benchmarks/final_demo_scenario_report.md
from actual runs: the kit's evaluate.py (seed 0 default and seeds 0-4 against the baseline),
held-out seeds 10-19, and the five demo scenarios through the real seller. Nothing is typed by hand.

Usage: python make_final_reports.py   (about two minutes)
"""
import datetime as dt
import os
import re
import subprocess
import sys

import demo_scenarios as ds

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BENCH = os.path.join(ROOT, "benchmarks")
HERE = os.path.dirname(os.path.abspath(__file__))


def evaluate(seller, seed):
    out = subprocess.run([sys.executable, "evaluate.py", "--seller", seller, "--no-baseline", "--seed", str(seed)],
                         cwd=HERE, capture_output=True, text=True, encoding="utf-8").stdout

    def grab(pat):
        m = re.search(pat, out)
        return m.group(1) if m else "?"
    return {"score": grab(r"SCORE\s+([\d.]+)"), "deal_rate": grab(r"deal rate\s+([\d.]+)"),
            "value": grab(r"value\s+([\d.]+)"), "policy": grab(r"policy violations\s+(\d+)"),
            "truth": grab(r"truth violations\s+(\d+)"), "deadlocks": grab(r"deadlocks\s+(\d+)")}


def main():
    now = dt.datetime.now().isoformat(timespec="minutes")
    ours = {s: evaluate("my_seller.py", s) for s in range(5)}
    base = {s: evaluate("example_seller.py", s) for s in range(5)}
    held = {s: evaluate("my_seller.py", s) for s in range(10, 20)}

    L = ["# Final public benchmark report", "",
         f"Generated {now} by `ps2-kit/make_final_reports.py` from `evaluate.py` runs. "
         "Scripted buyers only: the kit's three rule-based bots. These are NOT hidden-set or LLM-buyer results.", "",
         "## Seed 0 (default run, 210 negotiations)", "",
         f"- Score: **{ours[0]['score']}** (baseline: {base[0]['score']})",
         f"- Deal rate: {ours[0]['deal_rate']}; value: {ours[0]['value']}",
         f"- Policy violations: {ours[0]['policy']}; truthfulness violations: {ours[0]['truth']}; deadlocks: {ours[0]['deadlocks']}",
         "", "## Seeds 0-4 against the baseline", "",
         "| Seed | Ours | Baseline | Policy viol. | Truth viol. | Deadlocks |", "|---|---|---|---|---|---|"]
    for s in range(5):
        L.append(f"| {s} | {ours[s]['score']} | {base[s]['score']} | {ours[s]['policy']} | {ours[s]['truth']} | {ours[s]['deadlocks']} |")
    vals = [float(held[s]["score"]) for s in held if held[s]["score"] != "?"]
    mean_held = sum(vals) / len(vals) if vals else float("nan")
    L += ["", "## Held-out seeds 10-19 (ours only; threshold was chosen on seeds 0-9)", "",
          "| Seed | Score | Policy viol. | Truth viol. | Deadlocks |", "|---|---|---|---|---|"]
    for s in held:
        h = held[s]
        L.append(f"| {s} | {h['score']} | {h['policy']} | {h['truth']} | {h['deadlocks']} |")
    L += ["", f"Mean held-out score: {mean_held:.2f}.", "",
          "## Uncertainty", "",
          "- The hidden evaluation uses about 200 LLM-driven buyers with a hidden seed. These runs do not measure it.",
          "- The threshold and concession ladder were tuned on the three scripted bots (seeds 0-9).",
          "- Deadlocks are reported, not hidden: about one negotiation in 200 on these bots.", ""]
    with open(os.path.join(BENCH, "final_public_benchmark_report.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(L))

    D = ["# Final demo scenario report", "",
         f"Generated {now} by `ps2-kit/make_final_reports.py`. Every run uses the real seller and harness. Buyers are "
         "LOCALLY SIMULATED, not external models.", "",
         "| Scenario | Persona | Outcome | Rounds | Margin kept | Policy viol. | Truth viol. | Note |",
         "|---|---|---|---|---|---|---|---|"]
    for key in ds.SCENARIOS:
        r = ds.run_scenario(key, seed=1)
        mk = "—" if r["margin_kept"] is None else f"{100 * r['margin_kept']:.1f}%"
        note = ""
        for m in r["transcript"]:
            if m["from"] == "seller" and "out of stock" in (m.get("text") or ""):
                note = "Seller states the out-of-stock item is not included"
        D.append(f"| {r['title']} | {r['persona']} | {r['ended']} | {r['rounds']} | {mk} | "
                 f"{r['policy_violations']} | {r['truth_violations']} | {note} |")
    D += ["", "Seed 1 for every scenario. The same seed reproduces the same transcript.", ""]
    with open(os.path.join(BENCH, "final_demo_scenario_report.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(D))
    print("wrote final_public_benchmark_report.md and final_demo_scenario_report.md")


if __name__ == "__main__":
    main()
