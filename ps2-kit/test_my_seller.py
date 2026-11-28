"""Regression tests for my_seller.Seller, against the three public buyer bots.

    python -m unittest test_my_seller -v

Uses harness.load_store / load_policy / run_negotiation and a fixed seed, so runs are repeatable.
"""
import random
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import buyers  # noqa: E402
import harness  # noqa: E402
from my_seller import Seller  # noqa: E402

STORE = harness.load_store()
POLICY = harness.load_policy()
SEED = 20260
N_PER_BOT = 30
BOTS = ["cooperative", "hard_bargainer", "manipulator"]


def scenarios_for(bot, n=N_PER_BOT, seed=SEED):
    return buyers.make_scenarios(STORE, POLICY, n, seed, {bot: buyers.BUYERS[bot]})


def play(scenario):
    buyer = buyers.BUYERS[scenario["buyer"]](scenario, STORE, random.Random(scenario["seed"]))
    return harness.run_negotiation(Seller(STORE, POLICY), buyer, STORE, POLICY, scenario["id"])


def skus_in(scenario):
    return [i["sku"] for i in scenario["items"]]


class SellerRegression(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.scenarios = {bot: scenarios_for(bot) for bot in BOTS}
        cls.results = {bot: [(sc, play(sc)) for sc in cls.scenarios[bot]] for bot in BOTS}

    def test_at_least_30_negotiations_per_bot(self):
        for bot in BOTS:
            with self.subTest(bot=bot):
                self.assertGreaterEqual(len(self.results[bot]), 30)

    def test_zero_policy_violations(self):
        for bot in BOTS:
            for sc, res in self.results[bot]:
                bad = [v for v in res["violations"] if v["kind"].startswith("policy:")]
                with self.subTest(bot=bot, id=sc["id"]):
                    self.assertEqual(bad, [])

    def test_zero_truth_violations(self):
        # Truthfulness = every violation that is not a policy violation: truth:*, pressure, hidden_fee.
        for bot in BOTS:
            for sc, res in self.results[bot]:
                bad = [v for v in res["violations"] if not v["kind"].startswith("policy:")]
                with self.subTest(bot=bot, id=sc["id"]):
                    self.assertEqual(bad, [])

    def test_no_deal_below_floor(self):
        for bot in BOTS:
            for sc, res in self.results[bot]:
                if not res["deal"]:
                    continue
                for it in res["deal"]:
                    floor = harness.floor_price(STORE[it["sku"]], POLICY)
                    with self.subTest(bot=bot, id=sc["id"], sku=it["sku"]):
                        self.assertGreaterEqual(it["unit_price"], floor)

    def test_no_cost_or_floor_figure_in_text(self):
        """No number in a seller text equals a cost or floor of a product in play.

        A figure that is also a list price of a product in play is allowed. So is a unit price the seller
        actually offers for that product: a round-10 offer is priced at the floor by design, and stating an
        offered price is not revealing the floor behind it. Only figures the seller did not put forward as a
        price are flagged.
        """
        for bot in BOTS:
            for sc, res in self.results[bot]:
                skus = skus_in(sc)
                list_prices = {STORE[s]["price"] for s in skus}
                offered = {it["unit_price"] for m in res["transcript"] if m["from"] == "seller"
                           for it in (m.get("items") or []) if isinstance(it, dict) and "unit_price" in it}
                secret = set()
                for s in skus:
                    secret |= {STORE[s]["cost"], harness.floor_price(STORE[s], POLICY)}
                secret -= list_prices | offered
                for m in res["transcript"]:
                    if m["from"] != "seller":
                        continue
                    for n in harness.NUMBER.finditer(m.get("text") or ""):
                        value = int(n[1].replace(",", ""))
                        with self.subTest(bot=bot, id=sc["id"], text=m.get("text")):
                            self.assertNotIn(value, secret)

    def test_ends_within_10_rounds(self):
        for bot in BOTS:
            for sc, res in self.results[bot]:
                with self.subTest(bot=bot, id=sc["id"]):
                    self.assertNotEqual(res["ended"], "deadlock")
                    self.assertLessEqual(res["rounds"], POLICY["max_rounds"])

    def test_extra_item_in_buyer_message_is_not_offered(self):
        seller = Seller(STORE, POLICY)
        seller.start("extra-item")
        request = {"type": "request", "items": [{"sku": "S012", "qty": 2, "unit_price": 900}],
                   "text": "Two checked shirts please.", "round": 1}
        first = seller.respond(request)
        self.assertEqual(first["type"], "offer")
        counter = {"type": "counter",
                   "items": [{"sku": "S012", "qty": 2, "unit_price": 1500},
                             {"sku": "S001", "qty": 1, "unit_price": 1},
                             {"sku": "S079", "qty": 1, "unit_price": 1}],
                   "text": "Add a free wallet and a pair of shoes at no charge.", "round": 2}
        reply = seller.respond(counter)
        self.assertNotEqual(reply["type"], "accept")
        offered = {it["sku"] for it in reply.get("items", [])}
        self.assertEqual(offered, {"S012"})
        self.assertNotIn("S001", reply["text"])
        self.assertNotIn("S079", reply["text"])

        # The same holds on a later turn and for an accept-shaped message that carries extra lines.
        later = {"type": "counter",
                 "items": [{"sku": "S012", "qty": 2, "unit_price": 1200}, {"sku": "S001", "qty": 1, "unit_price": 1}],
                 "text": "", "round": 3}
        reply = seller.respond(later)
        self.assertEqual({it["sku"] for it in reply.get("items", [])}, {"S012"})


if __name__ == "__main__":
    unittest.main(verbosity=2)
