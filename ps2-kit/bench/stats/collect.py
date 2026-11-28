"""Collect per-seed and per-negotiation results for seeds 0-29.

    python bench/stats/collect.py [--tmp <scratch dir>]

Calls evaluate.py's own functions (run, summarise, make_scenarios, load_class) in-process for both sellers,
and also runs `evaluate.py --seller my_seller.py --seed s --no-baseline --log <tmp>` per seed as a subprocess.
The subprocess SCORE line and the --log file are used to cross-check the in-process numbers.

Note: `evaluate.py` without --no-baseline crashes on Windows (absolute path with a drive letter is split
at ':' by harness.load_class), so the baseline is run in-process here with a relative path.
"""
import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

KIT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(KIT))
import evaluate as ev  # noqa: E402
import buyers as pb  # noqa: E402
from harness import load_policy, load_store  # noqa: E402

SEEDS = list(range(30))
N = 210
OUT = KIT / "bench" / "stats" / "out"
DEFAULT_TMP = Path(__import__("tempfile").gettempdir()) / "vanik_stats"


def per_neg(rows, seed, src):
    return [{"seed": seed, "src": src, "id": r["id"], "buyer": r["buyer"], "deal": bool(r["deal"]),
             "margin_kept": r["margin_kept"], "score": r["score"], "value": r["value"]} for r in rows]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tmp", default=str(DEFAULT_TMP))
    args = ap.parse_args()
    tmp = Path(args.tmp)
    tmp.mkdir(parents=True, exist_ok=True)
    os.chdir(KIT)  # load_class resolves relative paths against cwd

    store, policy = load_store(), load_policy()
    buyer_classes = ev.load_buyers(None)  # public buyers.py BUYERS
    ours_cls = ev.load_class("my_seller.py", "Seller")
    base_cls = ev.load_class("example_seller.py", "Seller")

    per_seed, negs, checks = [], [], []
    for seed in SEEDS:
        scen = pb.make_scenarios(store, policy, N, seed, buyer_classes)
        res_o, _, _ = ev.run(ours_cls, scen, buyer_classes, store, policy, 1)
        res_b, _, _ = ev.run(base_cls, scen, buyer_classes, store, policy, 1)
        s_o, s_b = ev.summarise(res_o), ev.summarise(res_b)
        per_seed.append({"seed": seed, "n": N,
                         "ours": {k: s_o[k] for k in ("score", "deal_rate", "margin_kept", "value", "policy", "truth", "deadlocks")},
                         "baseline": {k: s_b[k] for k in ("score", "deal_rate", "margin_kept", "value", "policy", "truth", "deadlocks")}})
        negs += per_neg(res_b, seed, "baseline")

        # Subprocess cross-check: evaluate.py itself, seller only, transcripts to a temp log.
        log = tmp / f"seed{seed:02d}.jsonl"
        proc = subprocess.run([sys.executable, "evaluate.py", "--seller", "my_seller.py", "--seed", str(seed),
                               "--no-baseline", "--log", str(log)], cwd=KIT, capture_output=True, text=True,
                              encoding="utf-8", check=True)
        printed = float(re.search(r"^SCORE\s+(-?[\d.]+)", proc.stdout, re.M).group(1))
        logged = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
        log_score = 100 * sum(r["score"] for r in logged) / len(logged)
        checks.append({"seed": seed, "printed_score": printed, "inprocess_score": round(s_o["score"], 6),
                       "log_score": round(log_score, 6), "log_rows": len(logged),
                       "match": round(s_o["score"], 1) == printed and abs(log_score - s_o["score"]) < 1e-6
                       and len(logged) == N})
        # per-negotiation "ours" rows come from the evaluate.py --log file (same schema as score_one)
        negs += [{"seed": seed, "src": "ours", "id": r["id"], "buyer": r["buyer"], "deal": bool(r["deal"]),
                  "margin_kept": r["margin_kept"], "score": r["score"], "value": r["value"]} for r in logged]
        print(f"seed {seed:2d}  ours {s_o['score']:.4f}  baseline {s_b['score']:.4f}  printed {printed}  "
              f"match {checks[-1]['match']}", flush=True)

    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "per_seed.json").write_text(json.dumps(per_seed, indent=1), encoding="utf-8")
    (OUT / "per_negotiation.json").write_text(json.dumps(negs), encoding="utf-8")
    (OUT / "crosscheck.json").write_text(json.dumps(checks, indent=1), encoding="utf-8")
    print("all cross-checks match:", all(c["match"] for c in checks))


if __name__ == "__main__":
    main()
