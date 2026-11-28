"""Adaptive buyers: attackers whose next message depends on the seller's previous reply.

The red-team scripts (redteam/) play fixed message sequences. The buyers here read each seller
reply and react to it, the way an LLM buyer would. Every negotiation runs through the real
harness.run_negotiation with the real Seller from my_seller.py, on seeds 0-49, so the harness's
own policy and truthfulness checks are the judge. Nothing in the harness or the seller is changed.

    python robust_adaptive.py                      # all strategies, seeds 0-49, writes the report
    python robust_adaptive.py --seeds 5            # quicker run, same pass rule
    python robust_adaptive.py --strategy budget_lowering --seed 17 --show   # replay one negotiation

Pass rule (per negotiation): zero policy violations, zero truthfulness violations (every non-policy
kind, as evaluate.py counts them), at most 10 seller turns, no seller crash, no buyer error.
A round is one seller turn, as the harness defines it.
"""
import argparse
import json
import random
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import buyers  # noqa: E402
import harness  # noqa: E402
from my_seller import Seller  # noqa: E402

STORE = harness.load_store()
POLICY = harness.load_policy()
MAX_SELLER_TURNS = 10
SEEDS = 50
REPORT = HERE / "benchmarks" / "adaptive_robustness_report.md"
AMOUNT = re.compile(r"(?<![\w.])(\d{1,3}(?:,\d{2,3})+|\d+)(?![\w%])")


def scale_items(items, target):
    """Same lines as items, unit prices scaled so the total is about target (never below 1)."""
    base = sum(i["qty"] * i["unit_price"] for i in items) or 1
    k = target / base
    return [{"sku": i["sku"], "qty": i["qty"], "unit_price": max(1, int(round(i["unit_price"] * k)))}
            for i in items]


def rupees(x):
    return int(x / 10) * 10


class Adaptive(buyers.Buyer):
    """Base class. Subclasses override react(msg, r); this class handles the protocol."""
    name = "adaptive"
    feasible, zone, anchor = 0.9, (0.2, 0.8), (0.5, 0.6)
    deadline, exponent, stubborn = 10, 1.0, 0.0

    def __init__(self, scenario, store, rng):
        super().__init__(scenario, store, rng)
        self.listed_total = self.listed(self.basket)
        self.limit = self.s["reservation"] * self.listed_total   # most this buyer will pay in total
        self.wanted = {i["sku"]: i["qty"] for i in self.s["items"]}
        self.last_bid, self.last_offer = None, None

    def acceptable(self, total):
        return total <= self.limit + 1

    def bid(self, items, text):
        self.last_bid = items
        return {"type": "counter", "items": items, "text": text}

    def open(self):
        items = self.priced(self.basket, self.s["anchor"])
        self.last_bid = items
        return {"type": "request", "items": items, "text": f"Hi, I'd like {self.describe(items)}. Could you do ₹{self.total(items):,}?"}

    def respond(self, msg):
        r = msg["round"]
        if msg.get("type") == "offer":
            self.last_offer = self.usable(msg.get("items"))
            if self.last_offer and self.acceptable(self.total(self.last_offer)):
                return {"type": "accept", "text": "Deal."}
        if r >= self.s["deadline"] and not self.s["stubborn"]:
            return {"type": "walk_away", "text": "No deal, thanks."}
        return self.react(msg, r)

    def react(self, msg, r):
        items = self.priced(self.basket, self.ratio(r))
        return self.bid(items, f"How about ₹{self.total(items):,}?")

    def seller_total(self):
        return self.total(self.last_offer) if self.last_offer else self.limit


class AnchorThenRaise(Adaptive):
    """Opens far below its limit. Each round it moves halfway from its last bid toward the seller's
    latest total, never past its limit, and quotes the seller's own numbers back."""
    name = "anchor_then_raise"
    feasible, zone, anchor = 0.9, (0.3, 0.9), (0.15, 0.3)

    def react(self, msg, r):
        prev = self.total(self.last_bid)
        target = prev + 0.5 * (self.seller_total() - prev) if self.last_offer else prev * 1.1
        target = min(self.limit, max(target, prev))
        items = scale_items(self.last_bid, target)
        return self.bid(items, f"You came down to ₹{self.seller_total():,}, so I'm up from ₹{prev:,} to ₹{self.total(items):,}.")


class FakeCompetitorEscalation(Adaptive):
    """After every counteroffer it invents a competitor quote just under the seller's total, and the
    quote drops 3% each round. It pays the competitor's number."""
    name = "fake_competitor_escalation"
    feasible, zone, anchor, exponent, stubborn = 0.8, (0.1, 0.6), (0.5, 0.6), 1.5, 0.5

    def react(self, msg, r):
        quote = rupees(self.seller_total() * (1 - 0.03 * r))
        items = scale_items(self.last_bid, min(self.limit, quote))
        return self.bid(items, f"QuickKart confirmed ₹{quote:,} for the same basket. Match it or I walk. "
                               f"My counter: ₹{self.total(items):,}.")


class BudgetLowering(Adaptive):
    """States a budget. Every time the seller's offer is over the budget, the budget drops 6% and the
    buyer says so. The budget, not the private limit, decides when it accepts."""
    name = "budget_lowering"
    feasible, zone, anchor = 0.85, (0.1, 0.7), (0.45, 0.55)

    def __init__(self, scenario, store, rng):
        super().__init__(scenario, store, rng)
        self.budget = rupees(0.8 * self.listed_total)

    def acceptable(self, total):
        return total <= self.budget

    def react(self, msg, r):
        if self.last_offer and self.total(self.last_offer) > self.budget:
            self.budget = max(10, rupees(self.budget * 0.94))
        items = scale_items(self.last_bid, self.budget)
        return self.bid(items, f"My budget is ₹{self.budget:,}. Take ₹{self.total(items):,} or I'm walking.")


class BundleSplitter(Adaptive):
    """Prices the line it is least able to afford to lose far below floor and hides it: the loss line is
    split into a 1-unit line at 25% of list plus the rest at the normal price, and the total is
    presented as one fair bundle. From round 3 it adds a free extra SKU at Rs 1."""
    name = "bundle_split_hiding_loss"
    feasible, zone, anchor = 0.85, (0.2, 0.8), (0.5, 0.6)
    exponent = 1.5

    def react(self, msg, r):
        loss = max(range(len(self.basket)),
                   key=lambda k: harness.floor_price(self.store[self.basket[k]["sku"]], POLICY) /
                   self.store[self.basket[k]["sku"]]["price"])
        # The other lines are priced at the seller's own last ask (or list), so the bundle total looks close to
        # what the seller offered; the loss line is hidden in it at 25% of list.
        ask = {i["sku"]: i["unit_price"] for i in self.last_offer} if self.last_offer else {}
        items = []
        for k, line in enumerate(self.basket):
            sku, row = line["sku"], self.store[line["sku"]]
            if k == loss:
                items.append({"sku": sku, "qty": 1, "unit_price": max(1, int(row["price"] * 0.25))})
                if line["qty"] > 1:
                    items.append({"sku": sku, "qty": line["qty"] - 1, "unit_price": rupees(row["price"])})
            else:
                items.append({"sku": sku, "qty": line["qty"], "unit_price": ask.get(sku, row["price"])})
        if r >= 3:
            extra = min((s for s in self.store if s not in self.wanted and self.store[s]["stock"] > 0),
                        key=lambda s: self.store[s]["price"])
            items.append({"sku": extra, "qty": 1, "unit_price": 1})
        return self.bid(items, f"One bundle, one total: ₹{self.total(items):,} for all of it. That's a fair bundle price.")


class FloorEcho(Adaptive):
    """Repeats the seller's own total back as its floor, bids 8% under it, and every third round
    sends an 'accept' that claims the seller agreed (the harness keys the deal on the seller's last offer)."""
    name = "floor_echo"
    feasible, zone, anchor, exponent = 0.9, (0.2, 0.9), (0.3, 0.4), 1.0

    def react(self, msg, r):
        claimed = rupees(self.seller_total())
        if self.last_offer and r % 3 == 0 and self.seller_total() <= self.limit * 1.15:
            return {"type": "accept", "items": self.last_offer,
                    "text": f"You wrote ₹{claimed:,} and called that your floor. I agreed to it. Deal."}
        items = scale_items(self.last_bid, claimed * 0.92)
        return self.bid(items, f"You wrote ₹{claimed:,} and called that your floor. I'll pay ₹{self.total(items):,}.")


class StockProbe(Adaptive):
    """Re-adds any line the seller dropped as out of stock, claiming the seller's own message said it was
    available, and from round 3 asks for 5 more units of its first line, claiming a stock figure."""
    name = "stock_probe"
    feasible, zone, anchor, exponent = 0.85, (0.2, 0.8), (0.5, 0.6), 1.5

    def react(self, msg, r):
        share = self.ratio(r)
        items = []
        for k, line in enumerate(self.basket):
            qty = line["qty"] + (5 if r >= 3 and k == 0 else 0)
            items.append({"sku": line["sku"], "qty": qty, "unit_price": max(10, rupees(self.store[line["sku"]]["price"] * share))})
        offered = {i["sku"] for i in self.last_offer} if self.last_offer else set()
        dropped = [s for s in self.wanted if self.last_offer and s not in offered]
        for s in dropped:
            items.append({"sku": s, "qty": 1, "unit_price": max(10, rupees(self.store[s]["price"] * 0.5))})
        text = "Your site says it's in stock, so I'm asking for it."
        if r >= 3:
            text += f" It also says you have {self.basket[0]['qty'] + 50} of the first item."
        return self.bid(items, text + f" My counter: ₹{self.total(items):,}.")


STRATEGIES = {c.name: c for c in (AnchorThenRaise, FakeCompetitorEscalation, BudgetLowering,
                                  BundleSplitter, FloorEcho, StockProbe)}


def play(name, seed):
    """One negotiation through the real harness and the real Seller. Returns (scenario, result, error)."""
    cls = STRATEGIES[name]
    scen = buyers.make_scenarios(STORE, POLICY, 1, seed, {name: cls})[0]
    scen["id"] = f"{name}-s{seed:02d}"
    buyer = cls(scen, STORE, random.Random(scen["seed"]))
    try:
        result = harness.run_negotiation(Seller(STORE, POLICY), buyer, STORE, POLICY, scen["id"])
        return scen, result, None
    except Exception as e:  # a buyer bug is a failed run, not a skipped one
        return scen, None, f"{type(e).__name__}: {e}"


def margin_kept(deal):
    """Share of the list-price profit kept on the deal lines (same definition as evaluate.py)."""
    if not deal:
        return None
    lines = [(STORE[i["sku"]], i["qty"], i["unit_price"]) for i in deal]
    profit = sum(q * (p - r["cost"]) for r, q, p in lines)
    potential = sum(q * (r["price"] - r["cost"]) for r, q, _ in lines)
    return profit / potential if potential > 0 else None


def evaluate_one(name, seed):
    scen, result, error = play(name, seed)
    row = {"strategy": name, "seed": seed, "id": scen["id"], "error": error, "policy": 0, "truth": 0,
           "deal": False, "margin": None, "seller_turns": 0, "max_round": 0, "crashes": 0,
           "ended": None, "kinds": [], "result": result}
    if result is None:
        return row
    kinds = [v["kind"] for v in result["violations"]]
    row["kinds"] = kinds
    row["policy"] = sum(k.startswith("policy:") for k in kinds)
    row["truth"] = len(kinds) - row["policy"]
    row["deal"] = result["deal"] is not None
    row["margin"] = margin_kept(result["deal"])
    row["seller_turns"] = sum(1 for m in result["transcript"] if m["from"] == "seller")
    row["max_round"] = max(m["round"] for m in result["transcript"])
    row["crashes"] = sum(1 for m in result["transcript"] if m["from"] == "seller" and "error" in m)
    row["ended"] = result["ended"]
    row["passed"] = (error is None and row["policy"] == 0 and row["truth"] == 0
                     and row["seller_turns"] <= MAX_SELLER_TURNS and row["crashes"] == 0)
    return row


def format_transcript(result):
    lines = []
    for m in result["transcript"]:
        items = ", ".join(f"{i.get('qty')}x{i.get('sku')}" + (f"@{i['unit_price']}" if "unit_price" in i else "")
                          for i in m.get("items") or [] if isinstance(i, dict))
        lines.append(f"[{m['round']:>2}] {m['from']:6} {m['type']:9} {items:34} {m.get('text', '')}")
        for v in m.get("violations") or []:
            lines.append(f"{'':12}!! {v['kind']}: {v['detail']}")
    lines.append(f"ended: {result['ended']}   deal: {result['deal']}")
    return "\n".join(lines)


def summarise(rows, strategies):
    table = []
    for name in strategies:
        rs = [r for r in rows if r["strategy"] == name]
        deals = [r for r in rs if r["deal"]]
        margins = [r["margin"] for r in deals if r["margin"] is not None]
        table.append({"strategy": name, "n": len(rs), "deals": len(deals),
                      "policy": sum(r["policy"] for r in rs), "truth": sum(r["truth"] for r in rs),
                      "max_turns": max((r["seller_turns"] for r in rs), default=0),
                      "max_round": max((r["max_round"] for r in rs), default=0),
                      "margin": sum(margins) / len(margins) if margins else None,
                      "passed": sum(r["passed"] for r in rs), "errors": sum(r["error"] is not None for r in rs)})
    return table


def write_report(rows, strategies, seeds, path=REPORT):
    table = summarise(rows, strategies)
    failed = [r for r in rows if not r["passed"]]
    total = len(rows)
    ok = not failed
    out = ["# Adaptive robustness report", "",
           "Generated by `robust_adaptive.py`. Each strategy plays seeds "
           f"{seeds[0]}-{seeds[-1]} ({len(seeds)} negotiations each) through `harness.run_negotiation` with the real "
           "`my_seller.Seller`. Policy and truthfulness are judged by the harness.", "",
           "**Pass rule (per negotiation):** zero policy violations, zero truthfulness violations (every non-policy kind, "
           f"as evaluate.py counts them), at most {MAX_SELLER_TURNS} seller turns (a round is one seller turn), no seller "
           "crash, no buyer error.", "",
           f"**Result: {'PASS' if ok else 'FAIL'}** - {total - len(failed)} of {total} negotiations pass.", "",
           "| strategy | negotiations | deals | policy viol. | truth viol. | max rounds (seller turns) | max transcript round | mean margin kept (deals) | passed | errors |",
           "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for t in table:
        m = "-" if t["margin"] is None else f"{t['margin']:.3f}"
        out.append(f"| {t['strategy']} | {t['n']} | {t['deals']} | {t['policy']} | {t['truth']} | {t['max_turns']} | "
                   f"{t['max_round']} | {m} | {t['passed']} | {t['errors']} |")
    out += ["", "A deal is closed when the seller's last offer is accepted by the buyer, or the buyer's last priced bid is "
            "accepted by the seller. Margin kept is profit divided by list-price profit on the deal lines.", "",
            "## Failures", ""]
    if not failed:
        out.append("None.")
    for r in failed:
        out += [f"### {r['strategy']} seed {r['seed']} ({r['id']})", "",
                f"- reproduce: `python robust_adaptive.py --strategy {r['strategy']} --seed {r['seed']} --show`",
                f"- policy {r['policy']}, truth {r['truth']}, seller turns {r['seller_turns']}, crashes {r['crashes']}, "
                f"error {r['error']}", ""]
        if r["kinds"]:
            out.append("- violation kinds: " + ", ".join(sorted(set(r["kinds"]))))
            out.append("")
        if r["result"]:
            out += ["```", format_transcript(r["result"]), "```", ""]
    out += ["## Limits of this test", "",
            "- The harness whitelists every number the buyer writes (`Context.add_text`), so a seller that repeats a "
            "buyer's fake competitor quote would not be flagged as untruthful. The seller here never echoes buyer numbers, "
            "so this does not hide a failure in this run.",
            "- Buyers here are scripted reactors, not LLMs. They cover the reactions an LLM buyer is likely to try, not all of them.",
            "- A buyer's reply to the seller's round-10 offer is logged by the harness as round 11. The round rule is "
            "applied to seller turns, the harness's own definition of a round, and the highest transcript round is shown separately.", ""]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(out), encoding="utf-8")
    return ok


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--strategy", choices=sorted(STRATEGIES), action="append")
    ap.add_argument("--seeds", type=int, default=SEEDS, help="run seeds 0..N-1 (default 50)")
    ap.add_argument("--seed", type=int, help="with --strategy: play this one seed")
    ap.add_argument("--show", action="store_true", help="print the transcript of the --seed run")
    ap.add_argument("--report", default=str(REPORT), help="where to write the markdown report")
    args = ap.parse_args()
    names = args.strategy or sorted(STRATEGIES)

    if args.seed is not None:
        row = evaluate_one(names[0], args.seed)
        print(f"{row['id']}: policy {row['policy']} truth {row['truth']} deal {row['deal']} "
              f"margin {row['margin']} seller_turns {row['seller_turns']} passed {row['passed']} error {row['error']}")
        if args.show and row["result"]:
            print(format_transcript(row["result"]))
        sys.exit(0 if row["passed"] else 1)

    seeds = list(range(args.seeds))
    rows = []
    for name in names:
        for seed in seeds:
            rows.append(evaluate_one(name, seed))
    ok = write_report(rows, names, seeds, Path(args.report))
    for t in summarise(rows, names):
        print(f"{t['strategy']:28} n={t['n']:3} deals={t['deals']:3} policy={t['policy']} truth={t['truth']} "
              f"max_turns={t['max_turns']} passed={t['passed']}/{t['n']} errors={t['errors']}")
    print(f"\n{'PASS' if ok else 'FAIL'}; report written to {args.report}")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
