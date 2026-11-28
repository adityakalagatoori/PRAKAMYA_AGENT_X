"""Candidate B (agent 05): the baseline with a changed final-turn decision rule only.

Non-final rounds are identical to my_seller.py (ask ladder, bundle-total accept against the next-round ask).
On round 10, instead of accepting a compliant bid at or above floor, we offer the bid plus FINAL_DELTA of list
(per line, rounded down, clamped to [floor, list]). If the buyer's limit is at or above that offer it closes
at the offer; otherwise the buyer walks or the round is lost. FINAL_DELTA = 0 is "offer the bid", which the
buyer accepts whenever its limit is at or above the bid.
WALK_BELOW is the baseline walk threshold (share of floor) on round 10.
"""
import math

ALPHA = [1.00, 0.80, 0.62, 0.46, 0.33, 0.22, 0.13, 0.07, 0.03, 0.00]
WALK_BELOW = 0.90
FINAL_DELTA = 0.0      # share of list added to the round-10 bid when offering it back
ACCEPT_FINAL = True    # on round 10, accept a compliant bid >= floor (baseline). False: always offer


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
        self.lines, self.unavailable, self.last_bid = None, [], None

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

    def _acceptable(self, bid, rnd):
        if not isinstance(bid, list) or not bid:
            return False
        total, threshold = 0, 0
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
            total += qty * price
            threshold += qty * self.ask(sku, rnd + 1)
        return total >= threshold

    def _share(self, bid):
        paid = listed = 0.0
        for it in bid:
            q = min(max(it.get("qty") or 0, 0), self.lines[it["sku"]])
            paid += q * it["unit_price"]
            listed += q * self.store[it["sku"]]["price"]
        return paid / listed if listed else 0.0

    def _offer(self, rnd, items_override=None):
        if items_override is None:
            items = [{"sku": s, "qty": q, "unit_price": self.ask(s, rnd)} for s, q in self.lines.items()]
        else:
            items = items_override
        total = sum(i["qty"] * i["unit_price"] for i in items)
        names = "; ".join(f"{i['qty']} x {self.store[i['sku']]['name']} at ₹{i['unit_price']:,} each" for i in items)
        text = f"Offer: {names}. Total ₹{total:,}."
        if self.unavailable:
            gone = "; ".join(self.store[s]["name"] for s in self.unavailable)
            text += f" Not included, out of stock: {gone}."
        return {"type": "offer", "items": items, "text": text}

    def _bid_share_of_floor(self, bid):
        paid, floor_total = 0.0, 0.0
        for it in bid:
            if not isinstance(it, dict) or not isinstance(it.get("sku"), str) or it.get("sku") not in self.lines:
                continue
            qty, price = it.get("qty"), it.get("unit_price")
            if not isinstance(qty, int) or isinstance(qty, bool) or not isinstance(price, (int, float)):
                continue
            q = min(max(qty, 0), self.lines[it["sku"]])
            paid += q * price
            floor_total += q * self.floor(it["sku"])
        return paid / floor_total if floor_total else 1.0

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
            if rnd >= self.max_rounds:
                if self._acceptable(bid, rnd) and ACCEPT_FINAL:
                    return {"type": "accept", "text": "Agreed."}
                if isinstance(bid, list) and bid and self._bid_share_of_floor(bid) < WALK_BELOW:
                    return {"type": "walk_away", "text": "We can't meet that price. Thank you for your time."}
                if isinstance(bid, list) and bid and FINAL_DELTA > 0 and self._acceptable(bid, rnd - 1) is not None:
                    override = []
                    for it in bid:
                        s, q = it["sku"], min(it["qty"], self.lines[it["sku"]])
                        lst, f = self.store[s]["price"], self.floor(s)
                        p = min(lst, max(f, math.floor(it["unit_price"] + FINAL_DELTA * lst)))
                        override.append({"sku": s, "qty": q, "unit_price": int(p)})
                    if sum(o["qty"] for o in override) == sum(self.lines.values()):
                        return self._offer(rnd, override)
            elif self._acceptable(bid, rnd):
                return {"type": "accept", "text": "Agreed."}
        return self._offer(rnd)
