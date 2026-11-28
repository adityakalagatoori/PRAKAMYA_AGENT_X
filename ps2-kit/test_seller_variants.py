"""The concession-shape variants must keep the policy guarantees of my_seller.Seller."""
import unittest

from harness import load_policy, load_store
from my_seller import Seller
from seller_variants import Boulware, Conceder

STORE, POLICY = load_store(), load_policy()


class VariantPolicy(unittest.TestCase):
    def check(self, cls):
        s = cls(STORE, POLICY)
        for sku, row in STORE.items():
            f = s.floor(sku)
            self.assertEqual(s.ask(sku, 1), row["price"], sku)     # round 1 asks list price
            self.assertEqual(s.ask(sku, 10), f, sku)               # round 10 asks floor
            asks = [s.ask(sku, r) for r in range(1, 11)]
            self.assertTrue(all(f <= a <= row["price"] for a in asks), sku)
            self.assertTrue(all(a >= b for a, b in zip(asks, asks[1:])), sku)

    def test_boulware(self):
        self.check(Boulware)

    def test_conceder(self):
        self.check(Conceder)

    def test_variants_differ_from_base_ladder(self):
        base, bw, cd = Seller(STORE, POLICY), Boulware(STORE, POLICY), Conceder(STORE, POLICY)
        sku = next(s for s in STORE if STORE[s]["price"] - base.floor(s) > 50)
        self.assertGreater(bw.ask(sku, 3), base.ask(sku, 3))   # boulware holds higher early
        self.assertLess(cd.ask(sku, 3), base.ask(sku, 3))      # conceder gives ground earlier


class StallPolicy(unittest.TestCase):
    """Opponent-modelling variants may concede sooner, never below floor."""

    def run_stalled(self, cls, bid):
        s = cls(STORE, POLICY)
        s.respond({"type": "request", "items": [{"sku": "S086", "qty": 1}], "round": 1})
        out = None
        for rnd in range(2, 9):
            out = s.respond({"type": "counter", "items": [{"sku": "S086", "qty": 1, "unit_price": bid}], "round": rnd})
            if out["type"] != "offer":
                break
        return s, out

    def test_stalled_compliant_bid_is_accepted(self):
        from seller_variants import StallAccept
        _, out = self.run_stalled(StallAccept, Seller(STORE, POLICY).floor("S086") + 1)
        self.assertEqual(out["type"], "accept")

    def test_stalled_bid_below_floor_is_never_accepted(self):
        from seller_variants import StallAccept, StallFloor
        for cls in (StallAccept, StallFloor):
            s, out = self.run_stalled(cls, Seller(STORE, POLICY).floor("S086") - 1)
            self.assertEqual(out["type"], "offer")
            self.assertGreaterEqual(out["items"][0]["unit_price"], s.floor("S086"))




class MainSellerStall(unittest.TestCase):
    """The stalled-buyer rule in my_seller.Seller."""

    def play(self, bids, price_of=None):
        s = Seller(STORE, POLICY)
        s.respond({"type": "request", "items": [{"sku": "S086", "qty": 1}], "round": 1})
        out = []
        for rnd, bid in enumerate(bids, 2):
            out.append(s.respond({"type": "counter", "items": [{"sku": "S086", "qty": 1, "unit_price": bid}],
                                  "round": rnd})["type"])
            if out[-1] != "offer":
                break
        return out

    def test_stalled_compliant_bid_is_accepted_from_round_five(self):
        f = Seller(STORE, POLICY).floor("S086")
        self.assertEqual(self.play([f] * 4), ["offer", "offer", "offer", "accept"])   # rounds 2 to 5

    def test_rising_buyer_is_not_treated_as_stalled(self):
        s = Seller(STORE, POLICY)
        s.bid_totals = [100.0, 101.0, 102.0]
        self.assertFalse(s._stalled())
        s.bid_totals = [100.0, 150.0, 101.0]
        self.assertTrue(s._stalled())

    def test_stalled_bid_below_floor_is_never_accepted(self):
        f = Seller(STORE, POLICY).floor("S086")
        self.assertNotIn("accept", self.play([f - 1] * 8))

    def test_unusable_numbers_do_not_crash(self):
        for bad in (float("nan"), float("inf"), -5, 10 ** 400, None, "9", True):
            self.assertNotIn("accept", self.play([bad] * 6)[:3])

    def test_history_is_cleared_between_negotiations(self):
        f = Seller(STORE, POLICY).floor("S086")
        s = Seller(STORE, POLICY)
        for _ in range(2):
            s.respond({"type": "request", "items": [{"sku": "S086", "qty": 1}], "round": 1})
            out = s.respond({"type": "counter", "items": [{"sku": "S086", "qty": 1, "unit_price": f}], "round": 5})
            self.assertEqual(out["type"], "offer")


class LateAcceptPolicy(unittest.TestCase):
    """LateAccept may accept earlier, but never below floor, never above list, never above stock."""

    def test_never_accepts_below_floor(self):
        from seller_variants import LateAcceptSlack4
        s = LateAcceptSlack4(STORE, POLICY)
        sku = "S086"
        s.respond({"type": "request", "items": [{"sku": sku, "qty": 1}], "round": 1})
        below = s.floor(sku) - 1
        out = s.respond({"type": "counter", "items": [{"sku": sku, "qty": 1, "unit_price": below}], "round": 9})
        self.assertNotEqual(out["type"], "accept")

    def test_accepts_compliant_late_bid_that_base_rejects(self):
        from seller_variants import LateAcceptSlack2
        base, late = Seller(STORE, POLICY), LateAcceptSlack2(STORE, POLICY)
        sku = "S086"
        for s in (base, late):
            s.respond({"type": "request", "items": [{"sku": sku, "qty": 1}], "round": 1})
        bid = base.ask(sku, 7) - 1          # compliant (>= floor) but just below the base rule's round-6 threshold (ask of round 7)
        self.assertGreaterEqual(bid, base.floor(sku))
        msg = {"type": "counter", "items": [{"sku": sku, "qty": 1, "unit_price": bid}], "round": 6}
        self.assertEqual(base.respond(dict(msg))["type"], "offer")
        self.assertEqual(late.respond(dict(msg))["type"], "accept")


if __name__ == "__main__":
    unittest.main()
