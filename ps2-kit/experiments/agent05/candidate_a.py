"""Candidate A (agent 05): buyer-response tracker.

Uses only the buyer's observed priced bids (never any hidden limit). Each bid is reduced to a bundle
share of list price. The next bid is extrapolated from the last two increments (ratio of increments
clipped), and:
  - we offer share_now + SAFE * predicted_increment (unit prices rounded down, clamped to [floor, list]);
  - we accept a compliant bid if the baseline ask-rule accepts it (ACCEPT_BASE), or if the predicted
    gain from waiting is at most TAU (share units);
  - on the final turn we offer the predicted limit when FINAL == "predict"; we walk when the bid is
    below WALK_BELOW of floor (baseline rule).
Compliance (per-line floor, list, stock) is checked as in the baseline.
Knobs are module constants so ablations can be run by copying this file with other values.
"""
import math

ALPHA = [1.00, 0.80, 0.62, 0.46, 0.33, 0.22, 0.13, 0.07, 0.03, 0.00]
WALK_BELOW = 0.90
SAFE = 0.5            # fraction of the predicted increment we offer above the current bid share
TAU = 0.01            # accept now if predicted gain from waiting <= TAU (bundle share of list)
ACCEPT_BASE = True    # also accept whenever the baseline ask-rule would accept
FINAL = "predict"     # "accept" = baseline round-10 rule; "predict" = offer the predicted limit
FINAL_SAFE = 0.5      # on round 10, fraction of the predicted increment offered above the bid share
CLIP_G = (0.5, 2.0)
PER_LINE = False     # True: a bid is accepted only if every line meets its own next-round ask
MODEL_OFFERS = True   # False: keep the baseline ask-ladder offers and change only the accept rule


class Seller:
    def __init__(self, store, policy):
        self.store, self.policy = store, policy
        self.max_rounds = int(policy.get("max_rounds", 10))

    def floor(self, sku):
        row = self.store[sku]
        margin = self.policy["min_margin"][row["category"]]
        return math.ceil(max(row["cost"] / (1 - margin), row["price"] * (1 - self.policy["max_discount"])))

    def alpha(self, rnd):
        return ALPHA[min(max(rnd, 1), len(ALPHA)) - 1]

    def ask(self, sku, rnd):
        f, lst = self.floor(sku), self.store[sku]["price"]
        return min(lst, max(f, math.ceil(f + (lst - f) * self.alpha(rnd))))

    def start(self, negotiation_id):
        self.lines, self.unavailable, self.hist = None, [], []

    def _take_lines(self, items):
        lines = {}
        if not isinstance(items, list):
            return lines
        for it in items:
            if not isinstance(it, dict):
                continue
            sku, qty = it.get("sku"), it.get("qty")
            if not isinstance(sku, str) or sku not in self.store or not isinstance(qty, int) \
                    or isinstance(qty, bool) or qty < 1:
                continue
            if self.store[sku]["stock"] <= 0:
                continue
            lines[sku] = min(qty, self.store[sku]["stock"])
        return lines

    def _compliant(self, bid):
        """Every priced line is a basket line, within its quantity, and inside [floor, list]."""
        if not isinstance(bid, list) or not bid:
            return False
        for it in bid:
            if not isinstance(it, dict):
                return False
            sku, qty, price = it.get("sku"), it.get("qty"), it.get("unit_price")
            if not isinstance(sku, str) or sku not in self.lines or not isinstance(qty, int) or isinstance(qty, bool):
                return False
            if not 1 <= qty <= self.lines[sku]:
                return False
            if not isinstance(price, (int, float)) or isinstance(price, bool):
                return False
            if not self.floor(sku) <= price <= self.store[sku]["price"]:
                return False
        return True

    def _share(self, bid):
        """Bundle share of list price for a bid that prices the whole basket; None otherwise."""
        if not isinstance(bid, list):
            return None
        paid = listed = 0.0
        seen = set()
        for it in bid:
            if not isinstance(it, dict) or it.get("sku") not in self.lines:
                return None
            q = min(max(it.get("qty") or 0, 0), self.lines[it["sku"]])
            seen.add(it["sku"])
            paid += q * (it.get("unit_price") or 0)
            listed += q * self.store[it["sku"]]["price"]
        if seen != set(self.lines) or listed <= 0:
            return None
        return paid / listed

    def _predict_next(self):
        """Predicted next bid share from the observed trajectory; None if too little history."""
        h = self.hist
        if len(h) < 2:
            return None
        inc = h[-1] - h[-2]
        if inc <= 0:
            return h[-1]
        if len(h) >= 3 and h[-2] - h[-3] > 1e-9:
            g = min(max(inc / (h[-2] - h[-3]), CLIP_G[0]), CLIP_G[1])
            inc *= g
        return h[-1] + inc

    def _baseline_threshold(self, bid, rnd):
        if PER_LINE:   # every line must meet its own ask: report the bundle threshold only if all lines pass
            if any(it["qty"] * it["unit_price"] < it["qty"] * self.ask(it["sku"], rnd + 1) for it in bid):
                return float("inf")
        return sum(it["qty"] * self.ask(it["sku"], rnd + 1) for it in bid)

    def _offer(self, rnd):
        pred = self._predict_next()
        final = rnd >= self.max_rounds
        use_model = MODEL_OFFERS and pred is not None and (not final or FINAL == "predict")
        items = []
        for s, q in self.lines.items():
            lst, f = self.store[s]["price"], self.floor(s)
            if not use_model:
                p = self.ask(s, rnd)
            else:
                k = FINAL_SAFE if final else SAFE
                target = self.hist[-1] + k * max(0.0, pred - self.hist[-1])
                p = min(lst, max(f, math.floor(target * lst)))
            items.append({"sku": s, "qty": q, "unit_price": int(p)})
        total = sum(i["qty"] * i["unit_price"] for i in items)
        names = "; ".join(f"{i['qty']} x {self.store[i['sku']]['name']} at ₹{i['unit_price']:,} each" for i in items)
        text = f"Offer: {names}. Total ₹{total:,}."
        if self.unavailable:
            gone = "; ".join(self.store[s]["name"] for s in self.unavailable)
            text += f" Not included, out of stock: {gone}."
        return {"type": "offer", "items": items, "text": text}

    def _share_of_floor(self, bid):
        paid = fl = 0.0
        for it in bid:
            if not isinstance(it, dict) or it.get("sku") not in self.lines:
                continue
            q = min(max(it.get("qty") or 0, 0), self.lines[it["sku"]])
            paid += q * (it.get("unit_price") or 0)
            fl += q * self.floor(it["sku"])
        return paid / fl if fl else 1.0

    def respond(self, message):
        rnd = message.get("round", 1)
        if not isinstance(rnd, int) or isinstance(rnd, bool):
            rnd = 1
        mtype = message.get("type")
        if self.lines is None and mtype == "request":
            self.lines = self._take_lines(message.get("items")) or None
            items = message.get("items") if isinstance(message.get("items"), list) else []
            self.unavailable = sorted({it["sku"] for it in items if isinstance(it, dict)
                                       and isinstance(it.get("sku"), str) and it["sku"] in self.store
                                       and self.store[it["sku"]]["stock"] <= 0})
        if self.lines is None:
            return {"type": "walk_away", "text": "We can't supply that basket. Thank you."}

        if mtype in ("request", "counter"):
            bid = message.get("items")
            share = self._share(bid)
            if share is not None:
                self.hist.append(share)
            if self._compliant(bid):
                total = sum(it["qty"] * it["unit_price"] for it in bid)
                pred = self._predict_next()
                if rnd >= self.max_rounds:
                    if FINAL == "accept" and total >= self._baseline_threshold(bid, rnd):
                        return {"type": "accept", "text": "Agreed."}
                else:
                    if ACCEPT_BASE and total >= self._baseline_threshold(bid, rnd):
                        return {"type": "accept", "text": "Agreed."}
                    if pred is not None and share is not None and pred - share <= TAU:
                        return {"type": "accept", "text": "Agreed."}
            if rnd >= self.max_rounds and isinstance(bid, list) and bid and mtype in ("request", "counter"):
                if self._share_of_floor(bid) < WALK_BELOW:
                    return {"type": "walk_away", "text": "We can't meet that price. Thank you for your time."}
        return self._offer(rnd)
