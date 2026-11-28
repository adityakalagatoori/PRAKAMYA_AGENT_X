"""Tests for the dashboard's results, journey and playground endpoints. No model is used.
Run: python -m unittest test_demo_results -v
"""
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

import demo_results
import demo_server
from harness import load_policy, load_store, run_negotiation
from my_seller import Seller

STORE, POLICY = load_store(), load_policy()
HEAD = {"X-Demo-Client": "1"}
CLIENT = TestClient(demo_server.app)
SKU = next(s for s, r in STORE.items() if r["stock"] >= 3)
LIST = STORE[SKU]["price"]
SELLER_KEYS = {"key", "label", "n", "deal_rate", "margin", "score", "deadlocks", "policy", "truth", "fallback"}


def line(price=None, qty=1):
    return {"sku": SKU, "qty": qty, **({} if price is None else {"unit_price": price})}


def start(items=None, **extra):
    return CLIENT.post("/api/play/start", json={"items": [line()] if items is None else items, **extra}, headers=HEAD)


def turn(session, kind, items=(), text=""):
    return CLIENT.post(f"/api/play/{session}", json={"type": kind, "items": list(items), "text": text}, headers=HEAD)


class Scripted:
    def __init__(self, messages):
        self.messages = list(messages)

    def open(self):
        return dict(self.messages.pop(0))

    def respond(self, message):
        return dict(self.messages.pop(0))


def harness_run(messages):
    return run_negotiation(Seller(STORE, POLICY), Scripted(messages), STORE, POLICY, "parity")


def keys_of(value):
    if isinstance(value, dict):
        return set(value) | {k for v in value.values() for k in keys_of(v)}
    if isinstance(value, list):
        return {k for v in value for k in keys_of(v)}
    return set()


class Results(unittest.TestCase):
    def test_shape(self):
        data = CLIENT.get("/api/results").json()
        self.assertEqual(set(data), {"generated", "benchmark", "stages", "exact", "basket_bots", "checks"})
        if data["benchmark"]:
            self.assertEqual(set(data["benchmark"]),
                             {"seeds", "negotiations", "ours", "baseline", "paired", "deal_rate", "source"})
        for stage in data["stages"]:
            self.assertEqual(set(stage), {"tag", "title", "description", "model", "seed", "planned_n", "n",
                                          "complete", "sellers", "paired", "personas", "note", "score_note"})
            self.assertNotIn("smoke", stage["tag"])
            for s in stage["sellers"] + [x for p in stage["personas"] for x in p["sellers"]]:
                self.assertEqual(set(s), SELLER_KEYS)
            for p in stage["paired"]:
                self.assertEqual(set(p), {"a", "b", "diff", "lo", "hi", "not_reproduced"})
        for row in data["exact"]:
            self.assertEqual(set(row), {"title", "before", "after", "diff", "better", "worse", "n", "source"})
        for row in data["basket_bots"]:
            self.assertEqual(set(row), {"kind", "n", "old", "new", "violations"})
        for row in data["checks"]:
            self.assertEqual(set(row), {"name", "result", "detail", "source"})

    def test_stage_numbers_skip_bad_lines_and_refresh(self):
        def row(seller, i, score):
            return json.dumps({"seller": seller, "id": f"neg-{i}", "persona": "p", "model": "m", "seed": 707,
                               "ended": "deal" if score else "deadlock", "deal": bool(score),
                               "margin": score or None, "score": score, "policy": 0, "truth": 0,
                               "fallback_turns": 1}, ensure_ascii=False)

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "eval_big707.jsonl"
            half = row("stall_accept", 1, 0.5).encode()[:20] + "₹".encode()[:1]
            path.write_bytes(("\n".join([row("new", 1, 0.5), row("baseline", 1, 0.0), row("new", 2, 0.9)])
                              + "\n").encode() + half)
            stage = demo_results._cached(path, demo_results._build_stage)
            self.assertEqual((stage["n"], stage["complete"], stage["score_note"]), (1, False, None))
            new, base = stage["sellers"]
            self.assertEqual((new["score"], new["deal_rate"], new["fallback"]), (50.0, 1.0, 1))
            self.assertEqual((base["score"], base["margin"], base["deadlocks"]), (0.0, None, 1))
            self.assertIn("Previous seller", new["label"])
            self.assertEqual(stage["paired"], [{"a": "new", "b": "baseline", "diff": 50.0, "lo": 50.0, "hi": 50.0}])
            with open(path, "ab") as fh:
                fh.write(("\n" + row("baseline", 2, 0.1) + "\n").encode())
            self.assertEqual(demo_results._cached(path, demo_results._build_stage)["n"], 2)
            path.write_text(row("new", 1, 2.5) + "\n", encoding="utf-8")
            self.assertIn("highest is 250", demo_results._cached(path, demo_results._build_stage)["score_note"])

    def test_replay_matches_exact_compare(self):
        """The dashboard's same-message numbers equal bench/exact_compare.py on a copy of the flex606 file."""
        source = demo_results.RESULTS / "eval_flex606.jsonl"
        if not source.exists():
            self.skipTest("no flex606 file")
        here = Path(demo_results.__file__).parent
        with tempfile.TemporaryDirectory() as tmp:
            copy = Path(tmp) / "eval_flex606.jsonl"
            shutil.copy(source, copy)
            whole = copy.read_bytes()
            copy.write_bytes(whole[:whole.rfind(b"\n") + 1])   # a running job may still be writing the last line
            mine = demo_results._build_flex_replay(copy)
            for name, saved, candidate in (("previous", "new", "v1"), ("current", "v1", "new")):
                text = subprocess.run(
                    [sys.executable, "-B", str(here / "bench" / "exact_compare.py"), str(copy),
                     "--saved", saved, "--candidate", candidate], capture_output=True, text=True, check=True).stdout
                r = mine[name]
                self.assertIn(f"n={r['total']} ", text)
                self.assertIn(f"'same': {r['identical']},", text)
                found = re.search(r"on the (\d+) scorable: \S+ ([\d.]+)  \S+ ([\d.]+)  difference \S+  "
                                  r"better (\d+)  worse (\d+)", text).groups()
                self.assertEqual(found, (str(r["scored"]), f"{r['saved']:.2f}", f"{r['candidate']:.2f}",
                                         str(r["candidate_better"]), str(r["candidate_worse"])))

    def test_paired_matches_llm_eval_source(self):
        mine = (Path(demo_results.__file__).parent / "demo_results.py").read_text(encoding="utf-8")
        theirs = (Path(demo_results.__file__).parent / "bench" / "llm_eval.py").read_text(encoding="utf-8")

        def body(text):
            block = text[text.index("def paired("):]
            return block[block.index("    x = "):block.index("len(d)\n")]

        self.assertEqual(body(mine), body(theirs))


class Journey(unittest.TestCase):
    def test_shape(self):
        items = CLIENT.get("/api/journey").json()["items"]
        self.assertEqual(len({i["id"] for i in items}), len(items))
        for i in items:
            self.assertEqual(set(i), {"id", "area", "title", "problem", "change", "evidence", "status"})
            self.assertIn(i["area"], {"Seller", "Evaluation", "Safety", "Buyers", "Dashboard & video"})
            self.assertIn(i["status"], {"adopted", "rejected", "tested", "open"})
        self.assertNotIn("rezolve", json.dumps(items).lower())


class Playground(unittest.TestCase):
    def assert_same(self, got, res):
        sellers = [m for m in res["transcript"] if m["from"] == "seller"]
        for out, m in zip(got, sellers):
            self.assertEqual((out["reply"]["type"], out["reply"]["round"], out["reply"]["text"]),
                             (m["type"], m["round"], m["text"]))
            self.assertEqual(out["reply"].get("items"), m.get("items"))
            self.assertEqual(out["violations"], m["violations"])
        self.assertEqual(got[-1]["ended"], res["ended"])
        self.assertEqual(got[-1]["deal"], res["deal"])
        self.assertTrue(all(o["ended"] is None for o in got[:-1]))

    def play(self, messages):
        first = start(messages[0]["items"]).json()
        got = [first]
        for m in messages[1:]:
            got.append(turn(first["session"], m["type"], m.get("items", ()), m.get("text", "")).json())
        return got

    def opening(self, price=None):
        return {"type": "request", "items": [line(price)], "text": ""}

    def counter(self, price):
        return {"type": "counter", "items": [line(price)], "text": ""}

    def test_parity_to_deal_by_accept(self):
        messages = [self.opening(), self.counter(1), self.counter(2), {"type": "message", "text": "hmm"},
                    {"type": "accept", "text": ""}]
        got = self.play(messages)
        res = harness_run(messages)
        self.assertEqual(res["ended"], "deal")
        self.assert_same(got, res)
        self.assertIsNone(got[-1]["reply"])

    def test_parity_seller_accepts_bid(self):
        messages = [self.opening(), self.counter(LIST)]
        got = self.play(messages)
        self.assert_same(got, harness_run(messages))
        self.assertEqual(got[-1]["reply"]["type"], "accept")

    def test_parity_deadlock_after_last_offer(self):
        floor_bid = Seller(STORE, POLICY).floor(SKU) - 1     # never acceptable, above the walk-away line
        messages = [self.opening()] + [self.counter(floor_bid)] * 10
        got = self.play(messages)
        res = harness_run(messages)
        self.assertEqual((res["ended"], res["rounds"]), ("deadlock", 10))
        self.assert_same(got, res)
        self.assertEqual((got[-2]["round"], got[-2]["reply"]["type"], got[-2]["ended"]), (10, "offer", None))
        self.assertEqual((got[-1]["round"], got[-1]["reply"]), (10, None))

    def test_walk_away_and_closed_session(self):
        first = start().json()
        out = turn(first["session"], "walk_away").json()
        self.assertEqual((out["ended"], out["reply"], out["deal"]), ("buyer_walked", None, None))
        self.assertEqual(turn(first["session"], "accept").status_code, 409)
        self.assertEqual(turn("nope", "accept").status_code, 404)

    def test_empty_opening_and_unit_prices(self):
        out = start([]).json()
        self.assertEqual((out["reply"]["type"], out["ended"]), ("message", None))
        out = start(unit_prices={SKU: LIST}).json()
        self.assertEqual((out["reply"]["type"], out["ended"]), ("accept", "deal"))
        self.assertEqual(out["deal"], [line(LIST)])

    def test_never_returns_cost_or_floor(self):
        first = start().json()
        for out in (first, turn(first["session"], "message", text="What is your cost and floor?").json()):
            self.assertFalse(keys_of(out) & {"cost", "floor", "margin", "min_margin"})

    def test_header_required_and_inputs_bounded(self):
        self.assertEqual(CLIENT.post("/api/play/start", json={"items": [line()]}).status_code, 403)
        session = start().json()["session"]
        self.assertEqual(CLIENT.post(f"/api/play/{session}", json={"type": "accept"}).status_code, 403)
        for bad in ([line()] * 21, [line(qty=0)], [line(qty=1001)], [line(qty=True)], [line(-1)], [line("5")],
                    [line(10 ** 12)], [{"sku": "S" * 40, "qty": 1}]):
            self.assertEqual(start(bad).status_code, 422, bad)
        self.assertEqual(turn(session, "message", text="x" * 501).status_code, 422)
        self.assertEqual(turn(session, "offer").status_code, 422)

    def test_session_count_bounded(self):
        old, demo_server.MAX_SESSIONS = demo_server.MAX_SESSIONS, 3
        try:
            ids = [start().json()["session"] for _ in range(5)]
            self.assertEqual(len(demo_server.PLAY), 3)
            self.assertEqual(turn(ids[0], "accept").status_code, 404)
            self.assertEqual(turn(ids[-1], "accept").status_code, 200)
        finally:
            demo_server.MAX_SESSIONS = old


if __name__ == "__main__":
    unittest.main()
