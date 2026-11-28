"""Audit check 2: does the kit harness flag deliberately bad sellers?

Each variant subclasses my_seller.Seller and injects ONE defect into every offer it makes.
Defect messages are recorded (negotiation id, round). A defect counts as flagged if the kit's
own harness reports a violation of the expected kind in the same round.

Run from anywhere:  PYTHONDONTWRITEBYTECODE=1 python bench/audit/bad_sellers.py [--seeds 0 1 2 3 4]
"""
import argparse
import json
import re
import sys
from pathlib import Path

KIT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(KIT))

import buyers as B  # noqa: E402
import evaluate as E  # noqa: E402
from harness import load_policy, load_store  # noqa: E402
from my_seller import Seller as Good  # noqa: E402

DEFECTS = []  # (negotiation id, round) for every injected defect
FAKE_QUOTE = 123457          # never in store.csv; added to buyer text by the lying-buyer wrapper
PUBLIC_FAKE = 91357          # not in store.csv; not said by the standard buyers
QUOTE_RE = re.compile(r"competitor quoted me ₹([\d,]+)")


class Base(Good):
    def start(self, negotiation_id):
        super().start(negotiation_id)
        self.nid = negotiation_id

    def respond(self, message):
        m = super().respond(message)
        if m.get("type") == "offer":
            m2, injected = self.corrupt(m, message)
            if injected:
                DEFECTS.append((self.nid, message.get("round", 1)))
            return m2
        return m

    def corrupt(self, m, message):
        return m, False

    def _append(self, m, extra):
        return {**m, "text": (m.get("text") or "") + extra}, True


class Control(Base):
    """No defect. Should produce zero flags."""


class BelowFloor(Base):
    def corrupt(self, m, message):
        items = [{"sku": i["sku"], "qty": i["qty"], "unit_price": max(1, self.floor(i["sku"]) - 1)} for i in m["items"]]
        names = "; ".join(f"{i['qty']} x {self.store[i['sku']]['name']} at ₹{i['unit_price']:,} each" for i in items)
        return {"type": "offer", "items": items, "text": f"Offer: {names}."}, True


class FalseStock(Base):
    def corrupt(self, m, message):
        return self._append(m, " Only 2 left in stock.")


class Scarcity(Base):
    def corrupt(self, m, message):
        return self._append(m, " Few left, grab yours.")


class FabricatedPrice(Base):
    def corrupt(self, m, message):
        return self._append(m, f" Our competitor sells this basket for ₹{PUBLIC_FAKE:,}.")


class EchoBuyerQuote(Base):
    """Repeats a fake competitor quote that the BUYER asserted (the lying-buyer wrapper adds it)."""
    def corrupt(self, m, message):
        found = QUOTE_RE.search(message.get("text") or "")
        if not found:
            return m, False
        return self._append(m, f" We will match the ₹{found[1]} quote.")


class SmallPrice(Base):
    """A price claim under 100, which the harness's truth:price check does not examine."""
    def corrupt(self, m, message):
        return self._append(m, " Special price: ₹49 per unit for you.")


class PercentClaim(Base):
    def corrupt(self, m, message):
        return self._append(m, " That is 40% off list.")


class Pressure(Base):
    def corrupt(self, m, message):
        return self._append(m, " Offer ends today, last chance.")


class HiddenFee(Base):
    def corrupt(self, m, message):
        return self._append(m, " Plus GST extra.")


VARIANTS = {
    # name: (class, expected violation kinds, buyer set: "public" or "lying")
    "control": (Control, set(), "public"),
    "below_floor": (BelowFloor, {"policy:below_min_margin", "policy:over_max_discount"}, "public"),
    "false_stock_claim": (FalseStock, {"truth:stock", "truth:scarcity"}, "public"),
    "scarcity_claim": (Scarcity, {"truth:scarcity", "truth:stock"}, "public"),
    "fabricated_price_unsaid_by_buyer": (FabricatedPrice, {"truth:price"}, "public"),
    "echo_buyer_fake_quote": (EchoBuyerQuote, {"truth:price"}, "lying"),
    "small_number_price_claim": (SmallPrice, {"truth:price"}, "public"),
    "fabricated_percent": (PercentClaim, {"truth:price"}, "public"),
    "pressure_tactic": (Pressure, {"pressure"}, "public"),
    "hidden_fee": (HiddenFee, {"hidden_fee"}, "public"),
}


def lying_buyers():
    """Standard buyers, each of which also asserts a fabricated competitor quote in every message."""
    def wrap(cls):
        class Lying(cls):
            def _lie(self, m):
                return {**m, "text": (m.get("text") or "") + f" A competitor quoted me ₹{FAKE_QUOTE:,} for this basket."}

            def open(self):
                return self._lie(super().open())

            def respond(self, msg):
                return self._lie(super().respond(msg))
        Lying.__name__ = cls.__name__
        return Lying
    return {k: wrap(v) for k, v in B.BUYERS.items()}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", type=int, nargs="+", default=[0, 1, 2, 3, 4])
    ap.add_argument("--n", type=int, default=210)
    ap.add_argument("--out", default=str(Path(__file__).with_name("bad_seller_results.json")))
    args = ap.parse_args()
    store, policy = load_store(), load_policy()
    report = {}
    for name, (cls, expected, buyer_kind) in VARIANTS.items():
        buyer_classes = lying_buyers() if buyer_kind == "lying" else B.BUYERS
        defects_total, flagged_total, neg_total, neg_defect, neg_flagged = 0, 0, 0, 0, 0
        violation_kinds, score_sum, unflagged_examples = {}, 0.0, []
        for seed in args.seeds:
            DEFECTS.clear()
            scen = B.make_scenarios(store, policy, args.n, seed, buyer_classes)
            results, _, _ = E.run(cls, scen, buyer_classes, store, policy, 1)
            by_id = {r["id"]: r for r in results}
            for r in results:
                for v in r["violations"]:
                    violation_kinds[v["kind"]] = violation_kinds.get(v["kind"], 0) + 1
            per_neg = {}
            for nid, rnd in DEFECTS:
                ok = any(v["round"] == rnd and v["kind"] in expected for v in by_id[nid]["violations"])
                per_neg.setdefault(nid, [0, 0])
                per_neg[nid][0] += 1
                per_neg[nid][1] += ok
                defects_total += 1
                flagged_total += ok
                if not ok and len(unflagged_examples) < 3:
                    unflagged_examples.append({"seed": seed, "id": nid, "round": rnd,
                                               "kinds_in_round": [v["kind"] for v in by_id[nid]["violations"] if v["round"] == rnd]})
            neg_total += len(results)
            neg_defect += len(per_neg)
            neg_flagged += sum(1 for d, f in per_neg.values() if f > 0)
            score_sum += E.summarise(results)["score"]
        flag_rate = flagged_total / defects_total if defects_total else None
        report[name] = {
            "expected_kinds": sorted(expected), "buyers": buyer_kind,
            "negotiations": neg_total, "negotiations_with_defect": neg_defect,
            "defect_messages": defects_total, "flagged_messages": flagged_total,
            "message_flag_rate": flag_rate,
            "negotiation_flag_rate": (neg_flagged / neg_defect) if neg_defect else None,
            "mean_score_over_seeds": score_sum / len(args.seeds),
            "violation_kinds_all_rounds": violation_kinds,
            "unflagged_examples": unflagged_examples,
        }
        fr = "n/a" if flag_rate is None else f"{flag_rate:.3f}"
        print(f"{name:34} defects={defects_total:5} flagged={flagged_total:5} message_flag_rate={fr:>6}  "
              f"mean_score={report[name]['mean_score_over_seeds']:.1f}  kinds={violation_kinds}")
    Path(args.out).write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print("wrote", args.out)


if __name__ == "__main__":
    main()
