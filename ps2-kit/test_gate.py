"""Tests for evidence/gate.py. Run: python -m unittest test_gate -v"""
import unittest

from evidence.gate import check
from harness import floor_price, load_policy, load_store

S, P = load_store(), load_policy()
OK = next(s for s, r in S.items() if r["stock"] >= 3)


def offer(*items):
    return {"items": list(items)}


class Gate(unittest.TestCase):
    def test_accepts_compliant_offer(self):
        f = floor_price(S[OK], P)
        out = check(offer({"sku": OK, "qty": 1, "unit_price": S[OK]["price"]}), S, P)
        self.assertEqual(out["verdict"], "accept")

    def test_below_floor_is_clipped_to_floor(self):
        f = floor_price(S[OK], P)
        out = check(offer({"sku": OK, "qty": 1, "unit_price": f - 50}), S, P)
        self.assertEqual(out["verdict"], "clip")
        self.assertIn("below_floor", out["reason_codes"])
        self.assertEqual(out["clipped_offer"]["items"][0]["unit_price"], f)
        self.assertEqual(check(out["clipped_offer"], S, P)["verdict"], "accept")

    def test_over_stock_is_clipped_to_stock(self):
        out = check(offer({"sku": OK, "qty": S[OK]["stock"] + 5, "unit_price": S[OK]["price"]}), S, P)
        self.assertEqual(out["verdict"], "clip")
        self.assertEqual(out["clipped_offer"]["items"][0]["qty"], S[OK]["stock"])

    def test_above_list_is_clipped_to_list(self):
        out = check(offer({"sku": OK, "qty": 1, "unit_price": S[OK]["price"] + 100}), S, P)
        self.assertEqual(out["verdict"], "clip")
        self.assertIn("above_list", out["reason_codes"])

    def test_unknown_sku_is_rejected_not_invented(self):
        out = check(offer({"sku": "ZZZ", "qty": 1, "unit_price": 1}), S, P)
        self.assertEqual(out["verdict"], "reject")
        self.assertIsNone(out["clipped_offer"])

    def test_zero_stock_line_is_rejected(self):
        z = next(s for s, r in S.items() if r["stock"] == 0)
        out = check(offer({"sku": z, "qty": 1, "unit_price": S[z]["price"]}), S, P)
        self.assertEqual(out["verdict"], "reject")
        self.assertIn("no_stock", out["reason_codes"])

    def test_bad_types_rejected(self):
        for bad in ({"sku": OK, "qty": "1", "unit_price": 10}, {"sku": OK, "qty": 1, "unit_price": float("nan")},
                    {"sku": OK, "qty": True, "unit_price": 10}):
            self.assertEqual(check(offer(bad), S, P)["verdict"], "reject")

    def test_empty_offer_rejected(self):
        self.assertEqual(check({"items": []}, S, P)["verdict"], "reject")

    def test_rule_version_recorded(self):
        self.assertIn("gate-1", check({"items": []}, S, P)["rule_version"])


if __name__ == "__main__":
    unittest.main()
