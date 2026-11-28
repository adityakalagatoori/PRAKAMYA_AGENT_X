"""Replay chosen LLM-buyer scenarios with full transcripts. Usage: LLM_PROVIDER=ollama python bench/replay_llm.py neg-002 ..."""
import json, os, random, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import llm_buyers as lb
import buyers as pb
from harness import load_policy, load_store, run_negotiation
from my_seller import Seller
from evaluate import score_one
S, P = load_store(), load_policy()
scen = {s["id"]: s for s in pb.make_scenarios(S, P, 40, 202, lb.BUYERS)}
for nid in sys.argv[1:]:
    sc = scen[nid]
    buyer = lb.BUYERS[sc["buyer"]](sc, S, random.Random(sc["seed"]))
    res = run_negotiation(Seller(S, P), buyer, S, P, nid)
    s = score_one(res, sc, S, P)
    print(f"== {nid} {sc['buyer']} reservation={sc['reservation']} feasible={s['feasible']} ended={res['ended']} score={s['score']:.3f}")
    for m in res["transcript"]:
        items = ", ".join(f"{i.get('qty')}x{i.get('sku')}@{i.get('unit_price','')}" for i in (m.get("items") or []) if isinstance(i, dict))
        print(f"  R{m['round']:>2} {m['from']:6} {m['type']:9} {items[:60]:60} {str(m.get('text',''))[:110]}")
