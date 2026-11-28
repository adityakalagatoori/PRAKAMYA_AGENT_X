"""Tests for llm_buyers.py. Run from this folder: python -m unittest test_llm_buyers -v

No network: the negotiation tests run with GEMINI_API_KEY cleared (deterministic fallback), and the
enforcement tests replace the LLM call with a stub.
"""
import contextlib
import json
import os
import random
import sys
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import buyers as public_buyers  # noqa: E402
import llm_buyers  # noqa: E402
from harness import check_items, load_policy, load_store, run_negotiation  # noqa: E402
from my_seller import Seller  # noqa: E402

PERSONAS = {"llm_fair", "llm_hard_bargainer", "llm_manipulator", "llm_strategic"}


@contextlib.contextmanager
def no_key():
    saved = os.environ.pop("GEMINI_API_KEY", None)
    try:
        yield
    finally:
        if saved is not None:
            os.environ["GEMINI_API_KEY"] = saved


@contextlib.contextmanager
def fake_key():
    saved = os.environ.get("GEMINI_API_KEY")
    os.environ["GEMINI_API_KEY"] = "test-key-not-real"
    try:
        yield
    finally:
        if saved is None:
            os.environ.pop("GEMINI_API_KEY", None)
        else:
            os.environ["GEMINI_API_KEY"] = saved


class BuyersLoad(unittest.TestCase):
    def test_buyers_dict_loads(self):
        self.assertEqual(set(llm_buyers.BUYERS), PERSONAS)
        for name, cls in llm_buyers.BUYERS.items():
            with self.subTest(buyer=name):
                self.assertTrue(issubclass(cls, public_buyers.Buyer))
                self.assertIsNot(cls.open, public_buyers.Buyer.open)
                self.assertIsNot(cls.respond, public_buyers.Buyer.respond)


class Negotiations(unittest.TestCase):
    def test_one_negotiation_per_persona_has_no_policy_violations(self):
        store, policy = load_store(), load_policy()
        scenarios = public_buyers.make_scenarios(store, policy, 4, 0, llm_buyers.BUYERS)
        self.assertEqual({s["buyer"] for s in scenarios}, PERSONAS)
        with no_key():
            for sc in scenarios:
                with self.subTest(persona=sc["buyer"]):
                    buyer = llm_buyers.BUYERS[sc["buyer"]](sc, store, random.Random(sc["seed"]))
                    result = run_negotiation(Seller(store, policy), buyer, store, policy, sc["id"])
                    policy_bad = [v for v in result["violations"] if v["kind"].startswith("policy:")]
                    self.assertEqual(policy_bad, [], result["transcript"])
                    if result["deal"]:
                        self.assertEqual(check_items(result["deal"], store, policy), [])


class Enforcement(unittest.TestCase):
    """With a key set but the LLM call stubbed, the code limits must still hold."""

    def setUp(self):
        self.store, self.policy = load_store(), load_policy()
        self.sc = public_buyers.make_scenarios(self.store, self.policy, 1, 0,
                                               {"llm_fair": llm_buyers.LLMFair})[0]
        self.sc = dict(self.sc, reservation=0.5)   # a limit well below list price

    def offer_at_list(self):
        items = [{"sku": i["sku"], "qty": i["qty"], "unit_price": self.store[i["sku"]]["price"]}
                 for i in self.sc["items"]]
        return {"type": "offer", "items": items, "text": "Offer.", "round": 1}

    def buyer(self):
        return llm_buyers.LLMFair(self.sc, self.store, random.Random(1))

    def test_never_accepts_above_reservation_even_if_llm_says_accept(self):
        stub = mock.Mock(return_value=json.dumps({"action": "accept", "text": "Deal!"}))
        with fake_key(), mock.patch.object(llm_buyers, "_call_llm", stub):
            out = self.buyer().respond(self.offer_at_list())
        self.assertTrue(stub.called)
        self.assertNotEqual(out["type"], "accept")

    def test_accepts_within_reservation_when_llm_says_accept(self):
        msg = self.offer_at_list()
        for it in msg["items"]:
            it["unit_price"] = int(self.store[it["sku"]]["price"] * 0.4)
        stub = mock.Mock(return_value=json.dumps({"action": "accept", "text": "Deal!"}))
        with fake_key(), mock.patch.object(llm_buyers, "_call_llm", stub):
            out = self.buyer().respond(msg)
        self.assertEqual(out["type"], "accept")

    def test_counter_prices_never_negative_or_above_limit(self):
        prices = {i["sku"]: -500 for i in self.sc["items"]}
        stub = mock.Mock(return_value=json.dumps({"action": "counter", "text": "Hi.", "unit_prices": prices}))
        with fake_key(), mock.patch.object(llm_buyers, "_call_llm", stub):
            out = self.buyer().open()
        self.assertEqual(out["type"], "request")
        for it in out["items"]:
            self.assertGreaterEqual(it["unit_price"], 0)
            self.assertLessEqual(it["unit_price"], self.sc["reservation"] * self.store[it["sku"]]["price"])

    def test_llm_error_falls_back_to_deterministic_bot(self):
        stub = mock.Mock(side_effect=TimeoutError("timed out"))
        expected = llm_buyers.Cooperative(self.sc, self.store, random.Random(1)).open()
        with fake_key(), mock.patch.object(llm_buyers, "_call_llm", stub):
            got = self.buyer().open()
        self.assertTrue(stub.called)
        self.assertEqual(got["items"], expected["items"])

    def test_bad_llm_output_falls_back(self):
        stub = mock.Mock(return_value=json.dumps({"action": "counter", "text": "no prices here"}))
        with fake_key(), mock.patch.object(llm_buyers, "_call_llm", stub):
            out = self.buyer().respond(self.offer_at_list())
        self.assertIn(out["type"], ("counter", "walk_away"))

    def test_prompt_has_no_seller_cost_floor_or_policy(self):
        stub = mock.Mock(return_value=json.dumps({"action": "counter", "text": "Hi.",
                                       "unit_prices": {i["sku"]: 100 for i in self.sc["items"]}}))
        with fake_key(), mock.patch.object(llm_buyers, "_call_llm", stub):
            self.buyer().open()
        system, user = stub.call_args[0]
        text = (system + user).lower()
        for word in ("cost", "floor", "policy", "margin", "max_discount", "min_margin"):
            self.assertNotIn(word, text)

    def test_no_key_makes_no_llm_call(self):
        stub = mock.Mock(side_effect=AssertionError("must not be called"))
        with no_key(), mock.patch.object(llm_buyers, "_call_llm", stub):
            self.buyer().open()
            self.buyer().respond(self.offer_at_list())
        self.assertFalse(stub.called)


if __name__ == "__main__":
    unittest.main()
