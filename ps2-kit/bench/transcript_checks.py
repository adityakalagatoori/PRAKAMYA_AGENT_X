"""Exact checks from saved transcripts, without calling any model.

1. Old against current: feed each saved buyer message to bench/seller_v1.py. If its decisions (type and priced
   items) match every saved reply, the old seller would have had the identical negotiation.
2. Walk-away rules: a rule that only changes the final-round decision can be scored exactly, because everything
   before that round is unchanged. Walking scores 0.

    python bench/transcript_checks.py bench/results/eval_*.jsonl
"""
import json
import os
import statistics
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "bench"))

import seller_variants as sv  # noqa: E402
from deadlock_scripted import P, S, V1  # noqa: E402


def decision(m):
    return m.get("type"), [(i["sku"], i["qty"], i["unit_price"]) for i in m.get("items") or []]


def replay(cls, transcript):
    """(same, walked): do the replies match, and at which point does this seller first walk instead of offering?"""
    seller = cls(S, P)
    for k, m in enumerate(transcript[:-1]):
        if m["from"] != "buyer" or transcript[k + 1]["from"] != "seller":
            continue
        out, saved = seller.respond(dict(m)), transcript[k + 1]
        if decision(out) != decision(saved):
            return False, out["type"] == "walk_away" and saved["type"] == "offer"
    return True, False


def main():
    for path in sys.argv[1:]:
        with open(path, encoding="utf-8") as fh:
            rows = [r for r in map(json.loads, filter(str.strip, fh)) if r["seller"] == "new"]
        if not rows:
            continue
        same = sum(replay(V1, r["transcript"])[0] for r in rows)
        base = 100 * statistics.fmean(r["score"] for r in rows)
        dead = sum(r["ended"] == "deadlock" for r in rows)
        print(f"{os.path.basename(path)}: n={len(rows)}  score {base:.2f}  deadlocks {dead}  "
              f"old seller identical in {same}/{len(rows)}")
        for name, cls in (("walk_final", sv.WalkFinal), ("walk_stalled", sv.WalkStalled)):
            hit = [r for r in rows if replay(cls, r["transcript"])[1]]
            score = 100 * statistics.fmean(0 if r in hit else r["score"] for r in rows)
            print(f"   {name:13} walks in {len(hit):3} of them ({sum(r['ended'] == 'deadlock' for r in hit)} were "
                  f"deadlocks, {sum(r['deal'] for r in hit)} were deals)  score {score:.2f} ({score - base:+.2f})")


if __name__ == "__main__":
    main()
