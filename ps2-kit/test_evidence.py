"""Tests for the evidence package: seeds 0-4 through the harness, message equality, verification, tamper.

    python test_evidence.py -v
"""
import copy
import random
import tempfile
import unittest
from pathlib import Path

import buyers
import harness
import my_seller
from evidence import verify
from evidence.recording_seller import RecordingSeller

HERE = Path(__file__).resolve().parent
STORE = harness.load_store(HERE / "store.csv")
POLICY = harness.load_policy(HERE / "policy.json")
PUBLIC_SEEDS = range(5)          # seeds 0 to 4
NEG_PER_SEED = 3                 # one negotiation per buyer persona


def seller_messages(transcript):
    """The seller's messages as the buyer received them (harness bookkeeping removed)."""
    return [{k: v for k, v in m.items() if k not in ("from", "violations")}
            for m in transcript if m["from"] == "seller"]


def run_all(seller_factory):
    """Run every public scenario for seeds 0-4. Returns the list of harness results, in order."""
    seller = seller_factory()
    results = []
    for seed in PUBLIC_SEEDS:
        for sc in buyers.make_scenarios(STORE, POLICY, NEG_PER_SEED, seed):
            buyer = buyers.BUYERS[sc["buyer"]](sc, STORE, random.Random(sc["seed"]))
            results.append(harness.run_negotiation(seller, buyer, STORE, POLICY, sc["id"]))
    return results


def sample_offer_index(records):
    """Index of an offer record that has a following record (so a rehash breaks the next link)."""
    for i, r in enumerate(records[:-1]):
        if r["type"] == "offer" and r["lines"]:
            return i
    raise AssertionError("no suitable offer record in the log")


class SeedRun(unittest.TestCase):
    """Shared run over public seeds 0-4: a wrapped seller and a plain seller on identical scenarios."""

    @classmethod
    def setUpClass(cls):
        cls.recorder = RecordingSeller(STORE, POLICY)
        cls.wrapped = run_all(lambda: cls.recorder)
        cls.plain = run_all(lambda: my_seller.Seller(STORE, POLICY))

    def test_messages_identical_to_unwrapped_seller(self):
        self.assertEqual(len(self.wrapped), len(self.plain))
        for w, p in zip(self.wrapped, self.plain):
            self.assertEqual(seller_messages(w["transcript"]), seller_messages(p["transcript"]),
                             f"seller messages differ in {w['id']}")
            self.assertEqual(w["ended"], p["ended"], w["id"])
            self.assertEqual(w["deal"], p["deal"], w["id"])
        print(f"\nnegotiations: {len(self.wrapped)} (seeds 0-4, {NEG_PER_SEED} each); "
              f"seller messages compared: {sum(len(seller_messages(w['transcript'])) for w in self.wrapped)}")

    def test_one_record_per_seller_message(self):
        total = sum(len(seller_messages(w["transcript"])) for w in self.wrapped)
        self.assertEqual(len(self.recorder.records), total)
        kinds = {}
        for r in self.recorder.records:
            kinds[r["type"]] = kinds.get(r["type"], 0) + 1
        print(f"records: {len(self.recorder.records)} by type: {kinds}")

    def test_every_record_verifies(self):
        report = verify.verify_records(self.recorder.records, verify.load_store(), verify.load_policy())
        print(f"verification: ok={report['ok']} records={report['records']} failures={len(report['failures'])}")
        self.assertTrue(report["ok"], report["failures"][:3])
        self.assertEqual(report["records"], len(self.recorder.records))

    def test_wrapper_floor_matches_seller_floor(self):
        seller = my_seller.Seller(STORE, POLICY)
        checked = 0
        for r in self.recorder.records:
            for ln in r["lines"]:
                if ln.get("floor") is not None:
                    self.assertEqual(ln["floor"], seller.floor(ln["sku"]), ln["sku"])
                    checked += 1
        self.assertGreater(checked, 0)

    def test_chain_links_per_negotiation(self):
        recs = self.recorder.records
        for i, r in enumerate(recs):
            self.assertEqual(r["index"], i)
        self.assertEqual(recs[0]["prev_hash"], verify.GENESIS)
        for a, b in zip(recs, recs[1:]):
            self.assertEqual(b["prev_hash"], a["hash"])


class TamperTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        rec = RecordingSeller(STORE, POLICY)
        run_all(lambda: rec)
        cls.records = copy.deepcopy(rec.records)
        cls.store, cls.policy = verify.load_store(), verify.load_policy()
        cls.k = sample_offer_index(cls.records)

    def failing(self, records):
        report = verify.verify_records(records, self.store, self.policy)
        return {f["index"]: f["problems"] for f in report["failures"]}

    def test_tamper_without_rehash_fails_at_that_record(self):
        recs = copy.deepcopy(self.records)
        recs[self.k]["lines"][0]["unit_price"] += 1          # edit one line, keep the old hash
        fails = self.failing(recs)
        print(f"\ntamper (no rehash) at index {self.k}: failing indices {sorted(fails)}")
        self.assertEqual(sorted(fails), [self.k])
        self.assertTrue(any("record was edited" in p for p in fails[self.k]))

    def test_tamper_with_rehash_fails_at_next_record(self):
        recs = copy.deepcopy(self.records)
        ln = recs[self.k]["lines"][0]
        # Stay inside the policy band, so that only the chain is broken by the edit.
        ln["unit_price"] = ln["unit_price"] - 1 if ln["unit_price"] - 1 >= ln["floor"] else ln["unit_price"] + 1
        body = {k: v for k, v in recs[self.k].items() if k != "hash"}
        recs[self.k]["hash"] = verify.body_hash(body)         # attacker re-computes this record's hash
        fails = self.failing(recs)
        print(f"tamper (rehashed) at index {self.k}: failing indices {sorted(fails)}")
        self.assertNotIn(self.k, fails)
        self.assertIn(self.k + 1, fails)
        self.assertTrue(any("prev_hash" in p for p in fails[self.k + 1]))

    def test_tamper_below_floor_with_rehash_is_a_policy_failure(self):
        recs = copy.deepcopy(self.records)
        ln = recs[self.k]["lines"][0]
        ln["unit_price"] = ln["floor"] - 1
        body = {k: v for k, v in recs[self.k].items() if k != "hash"}
        recs[self.k]["hash"] = verify.body_hash(body)
        fails = self.failing(recs)
        print(f"tamper to below floor (rehashed) at index {self.k}: failing indices {sorted(fails)}")
        self.assertIn(self.k, fails)
        self.assertTrue(any("policy violation" in p for p in fails[self.k]))

    def test_deleted_middle_record_is_detected(self):
        recs = copy.deepcopy(self.records)
        del recs[self.k]
        self.assertIn(self.k, self.failing(recs))

    def test_truncated_tail_is_not_detected(self):
        # A documented limit: cutting records off the end leaves a valid chain.
        recs = copy.deepcopy(self.records)[:-1]
        self.assertEqual(self.failing(recs), {})


class NonCompliantSeller:
    """Inner seller that always offers one line below the margin and discount floor."""

    def __init__(self, store, policy):
        self.store, self.policy = store, policy

    def start(self, negotiation_id):
        pass

    def respond(self, message):
        sku = next(iter(self.store))
        price = self.store[sku]["cost"] // 2 or 1
        return {"type": "offer", "items": [{"sku": sku, "qty": 1, "unit_price": price}], "text": "Offer."}


class PolicyFailureTests(unittest.TestCase):
    def test_non_compliant_offer_is_flagged_on_its_record(self):
        rec = RecordingSeller(STORE, POLICY, inner=NonCompliantSeller(STORE, POLICY))
        rec.start("neg-x")
        rec.respond({"type": "request", "items": [{"sku": "S001", "qty": 1}], "round": 1})
        report = verify.verify_records(rec.records, verify.load_store(), verify.load_policy())
        self.assertFalse(report["ok"])
        problems = report["failures"][0]["problems"]
        self.assertTrue(any("below cost/(1-margin)" in p or "below list" in p for p in problems), problems)


class FloorAgreement(unittest.TestCase):
    def test_seller_floor_matches_exact_floor_except_known_case(self):
        # Known discrepancy: float arithmetic in my_seller.Seller.floor gives 637/0.7 = 910.0000000000001,
        # so ceil() returns 911 for S022 where the exact policy floor is 910. The seller is one rupee
        # stricter there, so it never offers below the policy floor. The verifier reports the mismatch.
        seller = my_seller.Seller(STORE, POLICY)
        vstore = verify.load_store()
        disagree = {}
        for sku in STORE:
            exact = verify.exact_floor(vstore[sku], POLICY)
            if seller.floor(sku) != exact:
                disagree[sku] = (seller.floor(sku), exact)
        print(f"\nfloor disagreements (seller, exact): {disagree}")
        self.assertEqual(disagree, {"S022": (911, 910)})


class CommandLine(unittest.TestCase):
    @staticmethod
    def offer_index(records):
        return next(i for i, r in enumerate(records) if r["type"] == "offer" and r["lines"])

    def test_cli_exit_status(self):
        rec = RecordingSeller(STORE, POLICY)
        run_all(lambda: rec)
        with tempfile.TemporaryDirectory() as d:
            good = Path(d) / "good.jsonl"
            good.write_text("\n".join(verify.canonical(r).decode() for r in rec.records) + "\n", encoding="utf-8")
            self.assertEqual(verify.main([str(good)]), 0)
            bad = Path(d) / "bad.jsonl"
            recs = copy.deepcopy(rec.records)
            recs[self.offer_index(recs)]["lines"][0]["unit_price"] = 1
            bad.write_text("\n".join(verify.canonical(r).decode() for r in recs) + "\n", encoding="utf-8")
            self.assertEqual(verify.main([str(bad)]), 1)


if __name__ == "__main__":
    unittest.main()
