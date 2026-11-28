"""Regression: a buyer must not be able to sell one SKU twice by sending two lines for it.
Found by the independent jury review (agent 08). Run: python -m unittest test_duplicate_sku -v
"""
import unittest

from harness import load_policy, load_store
from my_seller import Seller

STORE = load_store()
POLICY = load_policy()


class DuplicateSku(unittest.TestCase):
    def setUp(self):
        self.sku = next(s for s, r in STORE.items() if r["stock"] == 1)
        self.seller = Seller(STORE, POLICY)
        self.seller.start("dup")
        self.seller.respond({"type": "request", "round": 1,
                             "items": [{"sku": self.sku, "qty": 1, "unit_price": 1}]})

    def test_two_lines_for_one_sku_are_not_accepted(self):
        price = STORE[self.sku]["price"]
        bid = [{"sku": self.sku, "qty": 1, "unit_price": price},
               {"sku": self.sku, "qty": 1, "unit_price": price}]
        out = self.seller.respond({"type": "counter", "round": 2, "items": bid})
        self.assertNotEqual(out["type"], "accept")
        self.assertNotEqual(out["type"], "deal")

    def test_single_line_still_accepted(self):
        price = STORE[self.sku]["price"]
        out = self.seller.respond({"type": "counter", "round": 2,
                                   "items": [{"sku": self.sku, "qty": 1, "unit_price": price}]})
        self.assertEqual(out["type"], "accept")


if __name__ == "__main__":
    unittest.main()
