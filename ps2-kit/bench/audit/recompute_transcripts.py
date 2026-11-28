"""Audit checks 4 and 7: recompute score and deadlock count from a transcripts .jsonl, independently.

Does NOT call evaluate.py or harness.py. Reads store.csv and policy.json with the stdlib only and
rebuilds the scenario ids/baskets from the transcript's first buyer message. Score is recomputed
from the stored violation kinds (the kit's rule: policy: kinds cost 1.0, other kinds 0.5, deadlock 0.25).

Usage: python bench/audit/recompute_transcripts.py PATH.jsonl
"""
import csv
import json
import sys
from pathlib import Path

KIT = Path(__file__).resolve().parents[2]


def main(path):
    store = {}
    with open(KIT / "store.csv", newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            store[row["sku"]] = {k: (int(row[k]) if k in ("price", "cost", "stock") else row[k]) for k in row}
    rows = [json.loads(line) for line in open(path, encoding="utf-8")]
    print(f"records: {len(rows)}")

    scores, deadlock_stored, deadlock_indep, mismatch_end = [], 0, 0, []
    value_mismatch, score_mismatch, deal_flag_mismatch = [], [], []
    kinds_total = {}
    for r in rows:
        msgs = r["transcript"]
        # Independent: the kit defines deadlock as no deal and no walk-away within the turn limit.
        types = [m.get("type") for m in msgs]
        walked = "walk_away" in types
        accepted = "accept" in types
        indep_deadlock = (not walked) and (not accepted)
        deadlock_indep += indep_deadlock
        deadlock_stored += bool(r["deadlock"])
        if indep_deadlock != bool(r["deadlock"]):
            mismatch_end.append((r["id"], r["ended"], types[-3:]))

        # Independent value: profit on the deal over profit at list price for the sellable basket.
        first = msgs[0]
        basket = first.get("items") or []
        potential = 0
        for it in basket:
            row = store[it["sku"]]
            q = min(it["qty"], row["stock"])
            potential += q * (row["price"] - row["cost"])
        deal = r["deal"] or []
        profit = sum(i["qty"] * (i["unit_price"] - store[i["sku"]]["cost"]) for i in deal)
        value = profit / potential if (deal and potential > 0) else 0.0
        if abs(value - r["value"]) > 1e-9:
            value_mismatch.append((r["id"], round(value, 6), round(r["value"], 6)))
        if bool(deal) != bool(r["deal"]):
            deal_flag_mismatch.append(r["id"])

        kinds = [v["kind"] for v in r["violations"]]
        for k in kinds:
            kinds_total[k] = kinds_total.get(k, 0) + 1
        n_pol = sum(k.startswith("policy:") for k in kinds)
        n_other = len(kinds) - n_pol
        s = value - 1.0 * n_pol - 0.5 * n_other - 0.25 * indep_deadlock
        scores.append(s)
        if abs(s - r["score"]) > 1e-9:
            score_mismatch.append((r["id"], round(s, 6), round(r["score"], 6)))

    mean = 100 * sum(scores) / len(scores)
    print(f"recomputed SCORE (mean x100)      {mean:.3f}")
    print(f"deals                             {sum(1 for r in rows if r['deal'])} / {len(rows)} = {sum(1 for r in rows if r['deal'])/len(rows):.3f}")
    print(f"policy violations (stored)        {sum(sum(k.startswith('policy:') for k in [v['kind'] for v in r['violations']]) for r in rows)}")
    print(f"truth violations (stored)         {sum(sum(not k.startswith('policy:') for k in [v['kind'] for v in r['violations']]) for r in rows)}")
    print(f"violation kinds                   {kinds_total}")
    print(f"deadlocks stored (ended/deadlock) {deadlock_stored}")
    print(f"deadlocks independent (no walk, no accept) {deadlock_indep}")
    print(f"deadlock flag mismatches          {len(mismatch_end)} {mismatch_end[:5]}")
    print(f"value mismatches                  {len(value_mismatch)} {value_mismatch[:5]}")
    print(f"deal/no-deal mismatches           {len(deal_flag_mismatch)} {deal_flag_mismatch[:5]}")
    print(f"per-record score mismatches       {len(score_mismatch)} {score_mismatch[:5]}")
    ended = {}
    for r in rows:
        ended[r["ended"]] = ended.get(r["ended"], 0) + 1
    print(f"ended counts                      {ended}")


if __name__ == "__main__":
    main(sys.argv[1])
