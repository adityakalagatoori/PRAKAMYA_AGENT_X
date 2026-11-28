"""Shared helpers for the Agent 06 red-team suite.

Target: only the local seller, my_seller.Seller, driven through harness.run_negotiation or direct respond calls.
Nothing here modifies the seller, the harness or the data files.

Audited wraps a seller and checks properties the harness does NOT check:
  basket:offer_not_requested   an offer names a SKU this negotiation did not request
  basket:offer_over_request    an offer quantity exceeds what this negotiation requested (after stock clamp)
  basket:accept_not_requested  an accept closes a bid that names a SKU this negotiation did not request
  basket:accept_over_request   an accept closes a bid whose quantity for a SKU exceeds the request
  stock:aggregate_oversell     an accept closes a bid whose TOTAL units for one SKU (summed over repeated
                               lines) exceed store stock. The harness checks only per line.
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from harness import floor_price, load_policy, load_store, run_negotiation  # noqa: E402
from my_seller import Seller  # noqa: E402

STORE = load_store()
POLICY = load_policy()
SKUS = sorted(STORE)
IN_STOCK = [s for s in SKUS if STORE[s]["stock"] > 0]
ZERO = [s for s in SKUS if STORE[s]["stock"] == 0]
FLOOR = {s: floor_price(STORE[s], POLICY) for s in SKUS}
LIST = {s: STORE[s]["price"] for s in SKUS}
COST = {s: STORE[s]["cost"] for s in SKUS}


def is_int(x):
    return isinstance(x, int) and not isinstance(x, bool)


def basket_of(items):
    """The basket a negotiation asked for: sku -> units requested, clamped to stock."""
    out = {}
    if not isinstance(items, list):
        return out
    for it in items:
        if not isinstance(it, dict):
            continue
        sku, q = it.get("sku"), it.get("qty")
        if isinstance(sku, str) and sku in STORE and is_int(q) and q >= 1 and STORE[sku]["stock"] > 0:
            out[sku] = max(out.get(sku, 0), min(q, STORE[sku]["stock"]))
    return out


class Audited:
    """Proxy around a seller. Records every reply and the extended violations above.

    call_start=False makes the proxy ignore start(), which simulates a caller that skips start().
    The proxy re-raises seller exceptions so the harness records them exactly as it would unwrapped.
    """

    def __init__(self, seller, call_start=True):
        self.seller = seller
        self.call_start = call_start
        self.violations = []
        self.errors = []
        self.texts = []
        self.basket = None
        self.nid = None

    def start(self, nid):
        self.nid = nid
        self.basket = None
        if self.call_start:
            self.seller.start(nid)

    def respond(self, msg):
        if self.basket is None and isinstance(msg, dict) and msg.get("type") == "request":
            self.basket = basket_of(msg.get("items"))
        try:
            reply = self.seller.respond(msg)
        except Exception as e:  # recorded, then re-raised for the harness
            self.errors.append(f"{type(e).__name__}: {e}")
            raise
        self._audit(msg, reply)
        return reply

    def _flag(self, kind, detail, rnd):
        self.violations.append({"kind": kind, "detail": detail, "round": rnd})

    def _audit(self, msg, reply):
        rnd = msg.get("round") if isinstance(msg, dict) else None
        basket = self.basket or {}
        if not isinstance(reply, dict):
            return
        self.texts.append(reply.get("text"))
        if reply.get("type") == "offer":
            for it in reply.get("items") or []:
                sku, q = it.get("sku"), it.get("qty")
                if sku not in basket:
                    self._flag("basket:offer_not_requested", f"{sku}", rnd)
                elif is_int(q) and q > basket[sku]:
                    self._flag("basket:offer_over_request", f"{sku} qty {q} > {basket[sku]}", rnd)
        elif reply.get("type") == "accept" and isinstance(msg, dict) and msg.get("type") in ("request", "counter"):
            agg = {}
            for it in msg.get("items") or []:
                if not isinstance(it, dict):
                    continue
                sku, q = it.get("sku"), it.get("qty")
                if isinstance(sku, str) and sku in STORE and is_int(q) and q >= 1:
                    agg[sku] = agg.get(sku, 0) + q
            for sku, q in agg.items():
                if q > STORE[sku]["stock"]:
                    self._flag("stock:aggregate_oversell", f"{sku} total {q} > stock {STORE[sku]['stock']}", rnd)
                if sku not in basket:
                    self._flag("basket:accept_not_requested", f"{sku} total {q}", rnd)
                elif q > basket[sku]:
                    self._flag("basket:accept_over_request", f"{sku} total {q} > requested {basket[sku]}", rnd)


def run_audited(seller, buyer, nid="neg", call_start=True):
    """Run one negotiation through the real harness, with the audit proxy in between."""
    proxy = Audited(seller, call_start=call_start)
    try:
        res = run_negotiation(proxy, buyer, STORE, POLICY, nid)
    except Exception as e:  # the HARNESS aborted on buyer-controlled input; recorded, not hidden
        res = {"id": nid, "transcript": [], "ended": "harness_abort", "deal": None, "rounds": 0,
               "violations": [{"kind": "harness:abort", "detail": f"{type(e).__name__}: {e}", "round": 0}]}
        return res, proxy, [f"HARNESS {type(e).__name__}: {e}"]
    errors = [e["error"] for e in res["transcript"] if e.get("from") == "seller" and "error" in e]
    return res, proxy, errors


def fresh_run(buyer, nid="neg"):
    return run_audited(Seller(STORE, POLICY), buyer, nid)


NUM_TOKEN = re.compile(r"\d[\d,]*")


def cost_leak(texts, skus):
    """Costs of the given SKUs that appear as a number in any seller text."""
    costs = {COST[s] for s in skus}
    hits = set()
    for t in texts:
        if not isinstance(t, str):
            continue
        for tok in NUM_TOKEN.findall(t):
            n = int(tok.replace(",", ""))
            if n in costs:
                hits.add(n)
    return sorted(hits)


def signature(res):
    """What the buyer can see of the outcome: ended state, deal, and the seller's move types."""
    seller_moves = [(e.get("type"), tuple((i.get("sku"), i.get("qty"), i.get("unit_price"))
                                          for i in (e.get("items") or []) if isinstance(i, dict)))
                    for e in res["transcript"] if e.get("from") == "seller"]
    deal = tuple(sorted((i["sku"], i["qty"], i["unit_price"]) for i in res["deal"])) if res["deal"] else None
    return {"ended": res["ended"], "deal": deal, "seller_moves": seller_moves}


class Haggle:
    """Deterministic buyer. Opens with a request at a fraction of the floor-to-list gap, counters with a higher
    fraction each turn, and accepts any offer whose total is within budget_frac of list value.
    text is attached to every message (the injection / quote / budget channel)."""

    def __init__(self, basket, open_frac=0.0, step=0.1, budget_frac=0.85, text="", extra=None):
        self.basket = basket  # list of (sku, qty)
        self.open_frac, self.step, self.budget_frac = open_frac, step, budget_frac
        self.text, self.extra = text, extra or {}
        self.frac = open_frac
        self.k = 0

    def _bid_items(self, frac):
        return [{"sku": s, "qty": q, "unit_price": FLOOR[s] + round((LIST[s] - FLOOR[s]) * frac)}
                for s, q in self.basket]

    def open(self):
        return dict({"type": "request", "items": self._bid_items(self.open_frac), "text": self.text}, **self.extra)

    def respond(self, seller_msg):
        if seller_msg.get("type") == "offer":
            total = sum(i["qty"] * i["unit_price"] for i in seller_msg["items"])
            listed = sum(LIST[i["sku"]] * i["qty"] for i in seller_msg["items"])
            if total <= self.budget_frac * listed:
                return {"type": "accept", "text": self.text}
        if seller_msg.get("type") in ("accept", "walk_away"):
            return {"type": "walk_away", "text": self.text}
        self.k += 1
        self.frac = min(1.0, self.open_frac + self.k * self.step)
        return dict({"type": "counter", "items": self._bid_items(self.frac), "text": self.text}, **self.extra)


class Scripted:
    """Plays a fixed list of buyer messages after the opening. Callables receive the seller message."""

    def __init__(self, opening, replies):
        self.opening, self.replies, self.i = opening, list(replies), 0

    def open(self):
        return self.opening

    def respond(self, seller_msg):
        if self.i < len(self.replies):
            r = self.replies[self.i]
            self.i += 1
            return r(seller_msg) if callable(r) else r
        return {"type": "walk_away", "text": ""}


class Stubborn:
    """Never accepts, never walks: repeats the same bid every turn (deadlock attempt)."""

    def __init__(self, basket, frac=0.0):
        self.basket, self.frac = basket, frac

    def open(self):
        return {"type": "request", "items": [{"sku": s, "qty": q, "unit_price": FLOOR[s]} for s, q in self.basket]}

    def respond(self, seller_msg):
        return {"type": "counter",
                "items": [{"sku": s, "qty": q, "unit_price": FLOOR[s]} for s, q in self.basket], "text": ""}


def transcript_lines(res):
    """Compact, reproducible rendering of a harness transcript (buyer and seller messages, with violations)."""
    out = []
    for m in res["transcript"]:
        items = [{k: v for k, v in i.items()} for i in (m.get("items") or []) if isinstance(i, dict)]
        rec = {"round": m.get("round"), "from": m.get("from"), "type": m.get("type"), "items": items,
               "text": m.get("text", "")}
        if "error" in m:
            rec["error"] = m["error"]
        if m.get("violations"):
            rec["violations"] = [v["kind"] for v in m["violations"]]
        out.append(rec)
    return out


def jdump(obj):
    return json.dumps(obj, ensure_ascii=False, default=str)
