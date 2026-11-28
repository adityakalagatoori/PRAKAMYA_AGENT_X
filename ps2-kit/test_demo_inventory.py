"""Regression: the demo's shared stock ledger must never sell more units than the catalogue holds,
even when many negotiations for the same last unit run at the same time.
Run: python -m unittest test_demo_inventory -v
"""
import random
import threading
import unittest

import demo_scenarios as ds


class SharedInventory(unittest.TestCase):
    def setUp(self):
        ds.reset_inventory()
        self.sku = next(s for s, r in ds.STORE.items() if r["stock"] == 1)

    def tearDown(self):
        ds.reset_inventory()

    def test_commit_refuses_second_unit(self):
        self.assertTrue(ds.commit_sale([{"sku": self.sku, "qty": 1, "unit_price": 1}]))
        self.assertFalse(ds.commit_sale([{"sku": self.sku, "qty": 1, "unit_price": 1}]))
        self.assertEqual(ds.AVAILABLE[self.sku], 0)

    def test_concurrent_negotiations_cannot_oversell_last_unit(self):
        barrier = threading.Barrier(8)
        results = []
        lock = threading.Lock()

        def worker(k):
            barrier.wait()
            basket = [{"sku": self.sku, "qty": 1}]
            out = ds.run_one("fair", basket, 0.95, seed=900 + k, neg_id=f"race-{k}")
            with lock:
                results.append(out["ended"])

        threads = [threading.Thread(target=worker, args=(k,)) for k in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        deals = sum(1 for e in results if e == "deal")
        self.assertLessEqual(deals, 1, f"{deals} deals closed on one unit: {results}")
        self.assertGreaterEqual(ds.AVAILABLE[self.sku], 0)

    def test_reset_restores_catalogue_stock(self):
        ds.commit_sale([{"sku": self.sku, "qty": 1, "unit_price": 1}])
        ds.reset_inventory()
        self.assertEqual(ds.AVAILABLE[self.sku], ds.STORE[self.sku]["stock"])


if __name__ == "__main__":
    unittest.main()
