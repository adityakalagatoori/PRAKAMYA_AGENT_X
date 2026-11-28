"""Sweep module-level knobs of a candidate file on a seed set. Usage: sweep.py <candidate.py> <seeds> '<json of {knob:[values]}>' """
import sys, json, itertools, importlib.util, statistics
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import bench
from harness import load_class

cand, seeds, grid = sys.argv[1], bench.parse_seeds(sys.argv[2]), json.loads(sys.argv[3])
keys = list(grid)
for combo in itertools.product(*[grid[k] for k in keys]):
    cls = load_class(cand, "Seller")
    mod = sys.modules[cls.__module__] if cls.__module__ in sys.modules else None
    # load_class builds a fresh module each call; set knobs on that module
    mod = __import__("importlib").import_module("_x") if False else None
    spec = importlib.util.spec_from_file_location("cand_mod", cand)
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    for k, v in zip(keys, combo):
        setattr(m, k, v)
    rows = []
    for s in seeds:
        rows += bench.run_seed(m.Seller, s)
    a = bench.agg(rows)
    print(json.dumps({"knobs": dict(zip(keys, combo)), "score": round(a["score"], 2),
                      "deal": round(a["deal_rate"], 3), "margin": round(a["margin_kept"], 3),
                      "policy": a["policy"], "truth": a["truth"], "dead": a["deadlocks"],
                      "rounds": round(a["rounds"], 2)}), flush=True)
