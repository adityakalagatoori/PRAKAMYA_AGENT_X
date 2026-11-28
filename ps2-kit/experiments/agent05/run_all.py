"""Run every configuration on dev (0-9) and held-out (10-19, 20-29). Writes experiments/agent05/results.json."""
import sys, json, importlib.util, statistics
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import bench
from harness import load_class

CONFIGS = [
    ("baseline (my_seller.py)", str(bench.ROOT / "my_seller.py"), {}),
    ("A tracker offers+accept", str(HERE / "candidate_a.py"), {"MODEL_OFFERS": True, "ACCEPT_BASE": True, "SAFE": 0.5, "TAU": 0.0, "FINAL": "accept", "PER_LINE": False}),
    ("A tracker, accept-only", str(HERE / "candidate_a.py"), {"MODEL_OFFERS": False, "ACCEPT_BASE": True, "TAU": 0.0, "FINAL": "accept", "PER_LINE": False}),
    ("A accept-only, TAU 0.01", str(HERE / "candidate_a.py"), {"MODEL_OFFERS": False, "ACCEPT_BASE": False, "TAU": 0.01, "FINAL": "accept", "PER_LINE": False}),
    ("A round-10 predict, FINAL_SAFE 0", str(HERE / "candidate_a.py"), {"MODEL_OFFERS": True, "ACCEPT_BASE": True, "SAFE": 0.5, "TAU": 0.0, "FINAL": "predict", "FINAL_SAFE": 0.0, "PER_LINE": False}),
    ("B round-10 offer bid+0.5%", str(HERE / "candidate_b.py"), {"FINAL_DELTA": 0.005}),
    ("C per-line acceptance", str(HERE / "candidate_c.py"), {"PER_LINE": True}),
    ("A+C tracker + per-line", str(HERE / "candidate_a.py"), {"MODEL_OFFERS": True, "ACCEPT_BASE": True, "SAFE": 0.5, "TAU": 0.0, "FINAL": "accept", "PER_LINE": True}),
]
SETS = {"dev_0-9": range(0, 10), "heldout_10-19": range(10, 20), "heldout_20-29": range(20, 30)}


def load_with(path, knobs):
    spec = importlib.util.spec_from_file_location("cand_" + Path(path).stem, path)
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    for k, v in knobs.items():
        setattr(m, k, v)
    return m.Seller


out = {}
for label, path, knobs in CONFIGS:
    cls = load_with(path, knobs)
    out[label] = {"file": path, "knobs": knobs}
    for setname, seeds in SETS.items():
        rows, per_seed = [], {}
        for sd in seeds:
            r = bench.run_seed(cls, sd)
            rows += r
            a = bench.agg(r)
            per_seed[sd] = {"score": round(a["score"], 2), "deal": round(a["deal_rate"], 3),
                            "policy": a["policy"], "truth": a["truth"], "dead": a["deadlocks"]}
        a = bench.agg(rows)
        worst = min(per_seed, key=lambda k: per_seed[k]["score"])
        out[label][setname] = {
            "score": round(a["score"], 2),
            "score_sd_over_seeds": round(statistics.pstdev([v["score"] for v in per_seed.values()]), 2),
            "deal_rate": round(a["deal_rate"], 4), "feasible_deal_rate": round(a["feasible_deal_rate"], 4),
            "margin_kept": round(a["margin_kept"], 4), "value": round(a["value"], 4),
            "policy_violations": a["policy"], "truth_violations": a["truth"],
            "deadlocks": a["deadlocks"], "avg_rounds": round(a["rounds"], 3),
            "walked_seller": a["seller_walked"], "walked_buyer": a["buyer_walked"],
            "oracle_value": round(a["oracle_value"], 4),
            "per_persona": a["per_persona"], "worst_seed": worst, "worst_score": per_seed[worst]["score"]}
        print(label, setname, out[label][setname]["score"], out[label][setname]["deal_rate"],
              out[label][setname]["policy_violations"], out[label][setname]["truth_violations"], flush=True)
(HERE / "results.json").write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
print("wrote", HERE / "results.json")
