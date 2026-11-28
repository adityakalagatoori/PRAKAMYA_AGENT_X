"""Offline tests for the Gemini-only provider layer. No network: the SDK client is mocked.
Run: python -m unittest test_gemini_provider -v
"""
import os
import unittest
from types import SimpleNamespace
from unittest import mock

import llm_buyers as lb


class GeminiOnly(unittest.TestCase):
    def setUp(self):
        self._saved = {k: os.environ.get(k) for k in ("GEMINI_API_KEY", "GEMINI_MODEL")}
        os.environ.pop("GEMINI_API_KEY", None)
        os.environ.pop("GEMINI_MODEL", None)
        lb._client = None
        lb.USAGE.update(input_tokens=0, output_tokens=0, latencies_s=[], model=None)

    def tearDown(self):
        for k, v in self._saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        lb._client = None

    def test_disabled_without_key(self):
        self.assertFalse(lb._enabled())
        with self.assertRaises(RuntimeError):
            lb._call_llm("s", "u")

    def test_default_and_override_model(self):
        self.assertEqual(lb._model(), lb.DEFAULT_GEMINI_MODEL)
        os.environ["GEMINI_MODEL"] = "gemini-2.5-flash"
        self.assertEqual(lb._model(), "gemini-2.5-flash")

    def test_call_records_usage_and_uses_sdk(self):
        os.environ["GEMINI_API_KEY"] = "test-not-real"
        fake_resp = SimpleNamespace(text='{"action": "counter"}',
                                    usage_metadata=SimpleNamespace(prompt_token_count=120,
                                                                   candidates_token_count=30))
        client = mock.Mock()
        client.models.generate_content.return_value = fake_resp
        with mock.patch.object(lb, "_get_client", return_value=client):
            text = lb._call_llm("SYSTEM", "USER")
        self.assertEqual(text, '{"action": "counter"}')
        kwargs = client.models.generate_content.call_args.kwargs
        self.assertEqual(kwargs["model"], lb.DEFAULT_GEMINI_MODEL)
        self.assertEqual(kwargs["contents"], "USER")
        self.assertEqual(lb.USAGE["input_tokens"], 120)
        self.assertEqual(lb.USAGE["output_tokens"], 30)
        self.assertEqual(len(lb.USAGE["latencies_s"]), 1)

    def test_sdk_error_is_a_fallback_not_a_crash(self):
        os.environ["GEMINI_API_KEY"] = "test-not-real"
        client = mock.Mock()
        client.models.generate_content.side_effect = RuntimeError("503 unavailable")
        with mock.patch.object(lb, "_get_client", return_value=client):
            self.assertIsNone(lb._ask("s", "u"))
        self.assertEqual(lb.CALLS["failed"] >= 1, True)

    def test_source_label(self):
        buyer = lb.LLMFair({"items": [], "reservation": 0.5, "anchor": 0.4, "deadline": 10,
                            "exponent": 1, "stubborn": False, "seed": 1, "id": "x", "buyer": "llm_fair",
                            "feasible": True}, {}, __import__("random").Random(1))
        self.assertEqual(buyer.source, "fallback")
        buyer.gemini_turns = 3
        self.assertEqual(buyer.source, "llm")
        buyer.fallback_turns = 1
        self.assertEqual(buyer.source, "mixed")


if __name__ == "__main__":
    unittest.main()
