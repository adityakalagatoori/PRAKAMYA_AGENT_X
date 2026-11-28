"""All long LLM evaluations from docs/UPDATE_CHECKLIST.md, in order. Resumable: run it again after a stop.

    python bench/run_evals.py            # all stages
    python bench/run_evals.py t505       # only the named stages

Stages (tag, seed, negotiations, buyer set, sellers, model):
    t505      A6 tuning: opponent-modelling variants against the current seller
    big707    B2 large comparison on all seven buyer styles; confirms stall_accept on an untouched seed
    flex606   old seller against current one, buyers that change their basket
    atk808    B5 stronger attacker
    coder707  B1 second model
    small707  B1 third model
The held-back set (B3) is not listed. Run it once, after the seller is final:
    python bench/llm_eval.py --tag held909 --seed 909 --n 60 --buyers heldout --sellers new,baseline
"""
import ctypes
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
Q7 = "qwen2.5:7b-instruct"
STAGES = [
    ("t505", 505, 70, "all", "new,stall_accept,stall_floor", Q7),
    ("big707", 707, 210, "all", "new,baseline,stall_accept", Q7),
    ("flex606", 606, 200, "flex", "new,v1", Q7),
    ("atk808", 808, 40, "attacker", "new", Q7),
    ("coder707", 707, 70, "all", "new,baseline", "qwen2.5-coder:7b"),
    ("small707", 707, 70, "all", "new,baseline", "qwen2.5:1.5b-instruct"),
]


def keep_awake():
    """Ask Windows not to sleep while this process lives. No setting is changed; closing the lid still sleeps."""
    if sys.platform == "win32":
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | 0x00000001)


def main():
    keep_awake()
    wanted = sys.argv[1:]
    for tag, seed, n, buyers, sellers, model in STAGES:
        if wanted and tag not in wanted:
            continue
        print(f"=== {tag} start {time.strftime('%H:%M')}", flush=True)
        base = [sys.executable, str(HERE / "llm_eval.py"), "--tag", tag]
        subprocess.run(base + ["--seed", str(seed), "--n", str(n), "--buyers", buyers, "--sellers", sellers,
                               "--model", model], check=True, stdout=subprocess.DEVNULL)
        subprocess.run(base + ["--report"], check=True)
        print(f"=== {tag} done {time.strftime('%H:%M')}", flush=True)


if __name__ == "__main__":
    main()
