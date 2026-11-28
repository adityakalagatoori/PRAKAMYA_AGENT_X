"""Offline tests for the TraceWare adapter. HTTP is mocked: these are NOT live integration tests.
Run: python -m unittest test_traceware -v
"""
import io
import json
import socket
import unittest
import urllib.error

from integrations.traceware import DEFAULT_URL, TraceWareClient, build_observations

ENV_ON = {"TRACEWARE_ENABLED": "1", "REZOLVE_API_KEY": "test-not-real", "REZOLVE_MERCHANT_ID": "m-test"}
ACTIONS = [{"name": "add_to_basket",
            "attributes": {"product_id": "S014", "name": "Test Shirt", "quantity": 2, "price": 1934.0,
                           "result": '{"success": true}'}}]
TEXT = "Deal: 2 x Test Shirt (S014) at 1934 each. Total 3868."


class FakeResp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def opener_returning(payload):
    seen = {}

    def opener(req, timeout=None):
        seen["req"] = req
        seen["timeout"] = timeout
        return FakeResp(json.dumps(payload).encode("utf-8"))
    opener.seen = seen
    return opener


def opener_raising(exc):
    def opener(req, timeout=None):
        raise exc
    return opener


class TraceWareAdapter(unittest.TestCase):
    def client(self, opener, env=ENV_ON):
        from integrations.traceware import config_from_env
        return TraceWareClient(config_from_env(env), opener=opener)

    def test_disabled_by_default_and_never_sends(self):
        called = []

        def opener(req, timeout=None):
            called.append(req)
            raise AssertionError("must not call the network when disabled")
        v = self.client(opener, env={}).verify(TEXT, ACTIONS, "s1")
        self.assertEqual(v.status, "DISABLED")
        self.assertFalse(v.sendable)
        self.assertEqual(called, [])

    def test_valid_price_claim_passes(self):
        op = opener_returning({"result": {"decision": "PASS"}})
        v = self.client(op).verify(TEXT, ACTIONS, "s1")
        self.assertEqual(v.status, "PASS")
        self.assertTrue(v.sendable)
        req = op.seen["req"]
        self.assertEqual(req.full_url, DEFAULT_URL)
        self.assertEqual(req.get_header("X-api-key"), "test-not-real")
        body = json.loads(req.data.decode("utf-8"))
        self.assertEqual(body["metadata"]["merchant_id"], "m-test")
        self.assertEqual(body["output"], TEXT)
        self.assertEqual(body["observations"][0]["name"], "add_to_basket")
        self.assertEqual(body["observations"][0]["metadata"]["attributes"]["func.arg.price"], "1934.0")

    def test_incorrect_price_claim_is_blocked(self):
        op = opener_returning({"result": {"decision": "BLOCK"}})
        wrong = "Deal: 2 x Test Shirt at 1500 each."
        v = self.client(op).verify(wrong, ACTIONS, "s1")
        self.assertEqual(v.status, "BLOCK")
        self.assertFalse(v.sendable)

    def test_incorrect_stock_claim_is_blocked(self):
        v = self.client(opener_returning({"result": {"decision": "BLOCK"}})).verify(
            "We have 50 left.", ACTIONS, "s1")
        self.assertEqual(v.status, "BLOCK")

    def test_incorrect_bundle_total_is_blocked(self):
        v = self.client(opener_returning({"result": {"decision": "REGENERATE"}})).verify(
            "Bundle total 9999.", ACTIONS, "s1")
        self.assertEqual(v.status, "REGENERATE")
        self.assertFalse(v.sendable)

    def test_missing_evidence_is_indeterminate_and_not_sent(self):
        called = []

        def opener(req, timeout=None):
            called.append(req)
            return FakeResp(b"{}")
        v = self.client(opener).verify(TEXT, [], "s1")
        self.assertEqual(v.status, "INDETERMINATE")
        self.assertFalse(v.sendable)
        self.assertEqual(called, [], "no call is made when there is no evidence to send")

    def test_timeout_is_indeterminate(self):
        v = self.client(opener_raising(socket.timeout("timed out"))).verify(TEXT, ACTIONS, "s1")
        self.assertEqual(v.status, "INDETERMINATE")
        self.assertEqual(v.reason, "timeout")
        self.assertFalse(v.sendable)

    def test_authentication_failure_is_indeterminate(self):
        err = urllib.error.HTTPError(DEFAULT_URL, 401, "Unauthorized", {}, io.BytesIO(b""))
        v = self.client(opener_raising(err)).verify(TEXT, ACTIONS, "s1")
        self.assertEqual(v.status, "INDETERMINATE")
        self.assertIn("authentication failed", v.reason)
        self.assertFalse(v.sendable)

    def test_unknown_decision_is_indeterminate(self):
        v = self.client(opener_returning({"result": {"decision": "MAYBE"}})).verify(TEXT, ACTIONS, "s1")
        self.assertEqual(v.status, "INDETERMINATE")

    def test_missing_credentials_do_not_call_network(self):
        env = {"TRACEWARE_ENABLED": "1", "REZOLVE_API_KEY": "", "REZOLVE_MERCHANT_ID": "m"}
        v = self.client(opener_raising(AssertionError("no call expected")), env=env).verify(TEXT, ACTIONS, "s1")
        self.assertEqual(v.status, "INDETERMINATE")

    def test_fresh_id_per_call(self):
        ids = []

        def opener(req, timeout=None):
            ids.append(json.loads(req.data.decode("utf-8"))["id"])
            return FakeResp(json.dumps({"result": {"decision": "PASS"}}).encode("utf-8"))
        c = self.client(opener)
        c.verify(TEXT, ACTIONS, "s1")
        c.verify(TEXT, ACTIONS, "s1")
        self.assertEqual(len(set(ids)), 2)

    def test_observations_format(self):
        obs = build_observations(ACTIONS, "v-1")
        self.assertEqual(obs[0]["type"], "SPAN")
        self.assertEqual(obs[0]["id"], "v-1-0")


if __name__ == "__main__":
    unittest.main()


class VerifiedSellerWiring(unittest.TestCase):
    """Wrapper behaviour with a fake client. The real TraceWare is not called."""

    def _seller(self, status, reason=""):
        from integrations.verified_seller import VerifiedSeller
        from harness import load_policy, load_store
        from integrations.traceware import Verdict

        class FakeClient:
            def __init__(self):
                self.calls = []

            def verify(self, text, actions, session_id, user_id="buyer"):
                self.calls.append((text, actions))
                return Verdict(status, reason)
        client = FakeClient()
        vs = VerifiedSeller(load_store(), load_policy(), client=client)
        vs.start("t1")
        return vs, client

    def _request(self):
        from harness import load_store
        sku = sorted(load_store())[0]
        return {"type": "request", "round": 1, "items": [{"sku": sku, "qty": 1, "unit_price": 1}]}

    def test_pass_sends_the_offer(self):
        vs, client = self._seller("PASS")
        out = vs.respond(self._request())
        self.assertEqual(out["type"], "offer")
        self.assertEqual(len(client.calls), 1)
        self.assertEqual(client.calls[0][1][0]["name"], "add_to_basket")
        self.assertEqual(vs.audit[-1]["verdict"], "PASS")

    def test_block_replaces_the_offer_with_a_walk_away(self):
        vs, _ = self._seller("BLOCK", "claim mismatch")
        out = vs.respond(self._request())
        self.assertEqual(out["type"], "walk_away")
        self.assertEqual(vs.audit[-1]["verdict"], "BLOCK")

    def test_indeterminate_fails_closed(self):
        vs, _ = self._seller("INDETERMINATE", "timeout")
        self.assertEqual(vs.respond(self._request())["type"], "walk_away")

    def test_disabled_passes_through_and_is_audited(self):
        vs, _ = self._seller("DISABLED")
        self.assertEqual(vs.respond(self._request())["type"], "offer")
        self.assertEqual(vs.audit[-1]["verdict"], "DISABLED")


class VerifiedSellerAccept(unittest.TestCase):
    def test_accept_passes_through_without_a_check(self):
        from integrations.verified_seller import VerifiedSeller
        from harness import load_policy, load_store
        calls = []

        from integrations.traceware import Verdict

        class FakeClient:
            def verify(self, *a, **k):
                calls.append(a)
                return Verdict("PASS")
        vs = VerifiedSeller(load_store(), load_policy(), client=FakeClient())
        vs.start("t2")
        sku = sorted(load_store())[0]
        offer = vs.respond({"type": "request", "round": 1, "items": [{"sku": sku, "qty": 1, "unit_price": 1}]})
        self.assertEqual(offer["type"], "offer")
        self.assertEqual(len(calls), 1, "the offer is verified once")
        acc = vs.respond({"type": "counter", "round": 2, "items": [
            {"sku": sku, "qty": 1, "unit_price": offer["items"][0]["unit_price"]}]})
        self.assertEqual(acc["type"], "accept")
        self.assertEqual(len(calls), 1, "an accept is not sent for verification")
