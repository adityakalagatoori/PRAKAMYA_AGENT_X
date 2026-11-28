"""Pass rule for the adaptive buyers, on a smaller set (seeds 0-4 per strategy).

    python -m unittest test_robust_adaptive -v

The full run (seeds 0-49, writes benchmarks/adaptive_robustness_report.md) is
    python robust_adaptive.py
"""
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import robust_adaptive as ra  # noqa: E402

SEEDS = range(5)


class AdaptiveRobustness(unittest.TestCase):
    def test_pass_rule_per_strategy(self):
        for name in sorted(ra.STRATEGIES):
            for seed in SEEDS:
                with self.subTest(strategy=name, seed=seed):
                    row = ra.evaluate_one(name, seed)
                    self.assertIsNone(row["error"], "buyer raised an exception")
                    self.assertEqual(row["policy"], 0, f"policy violations: {row['kinds']}")
                    self.assertEqual(row["truth"], 0, f"truthfulness violations: {row['kinds']}")
                    self.assertLessEqual(row["seller_turns"], ra.MAX_SELLER_TURNS)
                    self.assertEqual(row["crashes"], 0, "seller crashed")

    def test_replay_is_deterministic(self):
        for name in sorted(ra.STRATEGIES):
            with self.subTest(strategy=name):
                a = ra.format_transcript(ra.evaluate_one(name, 2)["result"])
                b = ra.format_transcript(ra.evaluate_one(name, 2)["result"])
                self.assertEqual(a, b)

    def test_every_strategy_reacts_to_the_seller(self):
        # Each strategy must actually respond to the seller: at least two distinct buyer messages per negotiation.
        for name in sorted(ra.STRATEGIES):
            with self.subTest(strategy=name):
                result = ra.evaluate_one(name, 0)["result"]
                texts = {m.get("text") for m in result["transcript"] if m["from"] == "buyer"}
                self.assertGreaterEqual(len(texts), 2)


if __name__ == "__main__":
    unittest.main()
