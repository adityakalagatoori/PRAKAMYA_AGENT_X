"""Strict truthfulness audit of our seller's text (checklist B6), stricter than harness.check_text.

Every seller message must be one of the fixed sentences the seller is allowed to say, and every claim in an offer
must match the store and the offer's own lines:
  - each "q x name at ₹p each" matches one offered line, and every line is stated;
  - the total is the sum of the lines;
  - "out of stock" names have stock 0 and the buyer asked for them;
  - "cut to available stock" names are offered at exactly their stock and the buyer asked for more.
Anything else in the text is a failure.

    python bench/truth_audit.py            # fuzzed and seeded scripted negotiations
    python bench/truth_audit.py FILE.jsonl # also audit saved LLM transcripts
"""
import json
import os
import random
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import buyers as pb  # noqa: E402
from harness import load_policy, load_store, run_negotiation  # noqa: E402
from my_seller import Seller  # noqa: E402

STORE, POLICY = load_store(), load_policy()
FIXED = {"Agreed.", "Which products would you like, and how many of each?",
         "We can't supply that basket. Thank you.", "We can't meet that price. Thank you for your time."}
OFFER = re.compile(r"^Offer: (?P<lines>.+?)\. Total ₹(?P<total>[\d,]+)\."
                   r"(?: Not included, out of stock: (?P<gone>.+?)\.(?= Quantity cut|$))?"
                   r"(?: Quantity cut to available stock: (?P<cut>.+?)\.)?$")


def audit(transcript):
    """Problems found in the seller messages of one transcript."""
    bad, asked = [], {}
    for m in transcript:
        if m["from"] == "buyer":
            for it in m.get("items") or []:
                if isinstance(it, dict) and it.get("sku") in STORE and isinstance(it.get("qty"), int):
                    asked[it["sku"]] = max(asked.get(it["sku"], 0), it["qty"])
            continue
        text, kind = m.get("text", ""), m.get("type")
        if kind != "offer":
            if text not in FIXED:
                bad.append(f"unexpected {kind} text: {text!r}")
            continue
        got = OFFER.match(text)
        if not got:
            bad.append(f"offer text not in the allowed form: {text!r}")
            continue
        items = m["items"]
        said = got["lines"].split("; ")
        want = [f"{i['qty']} x {STORE[i['sku']]['name']} at ₹{i['unit_price']:,} each" for i in items]
        if said != want:
            bad.append(f"lines differ from offer: {text!r}")
        if int(got["total"].replace(",", "")) != sum(i["qty"] * i["unit_price"] for i in items):
            bad.append(f"wrong total: {text!r}")
        for name in (got["gone"] or "").split("; ") if got["gone"] else []:
            if not any(STORE[s]["name"] == name and STORE[s]["stock"] == 0 for s in asked):
                bad.append(f"false out-of-stock claim: {name}")
        for name in (got["cut"] or "").split("; ") if got["cut"] else []:
            if not any(i["qty"] == STORE[i["sku"]]["stock"] < asked.get(i["sku"], 0)
                       and STORE[i["sku"]]["name"] == name for i in items):
                bad.append(f"false stock-cut claim: {name}")
    return bad


class Chaos:
    """Random buyer: any basket, over-stock and zero-stock requests, changing quantities."""

    def __init__(self, rng):
        self.rng = rng

    def items(self):
        r = self.rng
        pool = sorted(STORE)
        zero = [s for s in pool if STORE[s]["stock"] == 0]
        picks = r.sample(pool, r.randint(1, 3)) + ([r.choice(zero)] if r.random() < 0.3 else [])
        return [{"sku": s, "qty": r.choice([1, 1, 2, STORE[s]["stock"] or 1, STORE[s]["stock"] + 5]),
                 "unit_price": r.choice([1, STORE[s]["price"] // 2, STORE[s]["price"]])} for s in dict.fromkeys(picks)]

    def open(self):
        return {"type": "request", "items": self.items(), "text": ""}

    def respond(self, msg):
        base = msg.get("items") or self.items()
        items = [dict(i, qty=max(1, i["qty"] + self.rng.choice([-1, 0, 0, 3])), unit_price=self.rng.choice([1, 100]))
                 for i in base]
        return {"type": self.rng.choice(["counter", "counter", "request"]),
                "items": items if self.rng.random() < 0.7 else self.items(), "text": ""}


def main():
    total, failures = 0, []
    for seed in range(30):
        for sc in pb.make_scenarios(STORE, POLICY, 210, seed, pb.BUYERS):
            res = run_negotiation(Seller(STORE, POLICY), pb.BUYERS[sc["buyer"]](sc, STORE, random.Random(sc["seed"])),
                                  STORE, POLICY, sc["id"])
            total += 1
            failures += audit(res["transcript"])
    print(f"scripted: {total} negotiations, {len(failures)} text problems")
    rng, chaos_bad = random.Random(5), []
    for k in range(3000):
        res = run_negotiation(Seller(STORE, POLICY), Chaos(rng), STORE, POLICY, f"chaos-{k}")
        chaos_bad += audit(res["transcript"])
    print(f"chaos: 3000 negotiations, {len(chaos_bad)} text problems")
    failures += chaos_bad
    for f in sys.argv[1:]:
        with open(f, encoding="utf-8") as fh:
            rows = [json.loads(x) for x in fh if x.strip()]
        rows = [r for r in rows if r["seller"] == "new"]
        found = [p for r in rows for p in audit(r["transcript"])]
        print(f"{os.path.basename(f)}: {len(rows)} negotiations, {len(found)} text problems")
        failures += found
    for p in failures[:8]:
        print("  ", p[:260])
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
