"""Run chosen sellers on one set of LLM-buyer scenarios (same seeds, same buyers) and save paired results.

Usage: LLM_PROVIDER=ollama python bench/llm_ablation.py --seed 202 --n 40 --sellers ours,nowalk,baseline
Sellers: ours = my_seller.Seller; nowalk = experiments/llm/nowalk_seller.py; baseline = example_seller.Seller.
"""
import argparse, datetime as dt, importlib.util, json, os, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import llm_buyers as lb
import buyers as pb
from harness import load_policy, load_store
from bench.llm_compare import play, summary  # noqa: E402

def load(name):
    if name == "ours":
        from my_seller import Seller
        return Seller
    if name == "baseline":
        from example_seller import Seller
        return Seller
    path = os.path.join(ROOT, "experiments", "llm", f"{name}_seller.py")
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
    return mod.Seller

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, required=True)
    ap.add_argument("--n", type=int, default=40)
    ap.add_argument("--sellers", default="ours,nowalk,baseline")
    a = ap.parse_args()
    if lb._provider() != "ollama":
        sys.exit("Set LLM_PROVIDER=ollama")
    S, P = load_store(), load_policy()
    scen = pb.make_scenarios(S, P, a.n, a.seed, lb.BUYERS)
    out = {"seed": a.seed, "n": a.n, "temperature": os.environ.get("LLM_TEMPERATURE", "0"), "sellers": {}}
    for name in a.sellers.split(","):
        rows = play(load(name), scen)
        out["sellers"][name] = {"summary": summary(rows), "rows": rows}
        print(name, json.dumps(out["sellers"][name]["summary"]), flush=True)
    rd = os.path.join(ROOT, "bench", "results")
    os.makedirs(rd, exist_ok=True)
    path = os.path.join(rd, f"ablation_seed{a.seed}_{dt.datetime.now().strftime('%Y%m%dT%H%M%S')}.json")
    json.dump(out, open(path, "w", encoding="utf-8"), indent=1, default=str)
    print("saved", path)

if __name__ == "__main__":
    main()
