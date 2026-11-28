"""Tests for the local evidence verifier. Run: python -m unittest test_local_verifier -v"""
import unittest

from harness import load_policy, load_store
from integrations.local_verifier import LocalEvidenceVerifier


class LocalVerifier(unittest.TestCase):
    def setUp(self):
        self.store = load_store()
        self.policy = load_policy()
        self.v = LocalEvidenceVerifier()
        self.sku = next(s for s, r in self.store.items() if r["stock"] >= 3)
        self.price = self.store[self.sku]["price"]

    def test_valid_price_and_stock_verified(self):
        items = [{"sku": self.sku, "qty": 1, "unit_price": self.price}]
        recs = self.v.verify_offer(f"Total {self.price:,}.", items, self.store, self.policy)
        self.assertEqual(LocalEvidenceVerifier.overall(recs), "VERIFIED")

    def test_incorrect_price_rejected(self):
        items = [{"sku": self.sku, "qty": 1, "unit_price": 1}]
        recs = self.v.verify_offer("Offer.", items, self.store, self.policy)
        self.assertEqual(LocalEvidenceVerifier.overall(recs), "REJECTED")

    def test_incorrect_stock_rejected(self):
        zero = next(s for s, r in self.store.items() if r["stock"] == 0)
        recs = self.v.verify_offer("Offer.", [{"sku": zero, "qty": 1, "unit_price": 1000}], self.store, self.policy)
        self.assertEqual(LocalEvidenceVerifier.overall(recs), "REJECTED")

    def test_unsupported_figure_in_text_is_unverified(self):
        items = [{"sku": self.sku, "qty": 1, "unit_price": self.price}]
        recs = self.v.verify_offer("We have a deal at 987,654.", items, self.store, self.policy)
        self.assertEqual(LocalEvidenceVerifier.overall(recs), "UNVERIFIED")

    def test_missing_items_unverifiable(self):
        recs = self.v.verify_offer("Offer.", [], self.store, self.policy)
        self.assertEqual(LocalEvidenceVerifier.overall(recs), "UNVERIFIED")

    def test_unknown_sku_rejected(self):
        recs = self.v.verify_offer("Offer.", [{"sku": "ZZZ", "qty": 1, "unit_price": 1}], self.store, self.policy)
        self.assertEqual(LocalEvidenceVerifier.overall(recs), "REJECTED")

    def test_provider_label_is_honest(self):
        self.assertIn("simulation mode", LocalEvidenceVerifier.provider)
        self.assertNotIn("TraceWare", LocalEvidenceVerifier.provider)


if __name__ == "__main__":
    unittest.main()
