"""Our seller for Selling to Machines.

Interface (starter kit): class Seller with __init__(store, policy), start(negotiation_id), respond(message).
Deterministic, no LLM. Buyer free text is never read for decisions: only the numeric fields of priced
items matter. Seller text quotes only unit prices, line totals and basket totals that are in play.

Pricing (per SKU, per round)
- floor(sku) = ceil(max(cost / (1 - min_margin[category]), list * (1 - max_discount))). Never sold below it.
- ask(sku, r) = min(list, max(floor, ceil(floor + (list - floor) * ALPHA[r]))). ALPHA shrinks each round,
  so the ask moves from list (round 1) to floor (round 10).

Negotiation state machine (one instance may serve many negotiations; see ARCHITECTURE_SELLER.md)
- States: NO_BASKET (self.lines is None) and BASKET (self.lines maps sku -> qty, already capped at stock).
- Reset: start(), and any request whose round is 1, return the instance to NO_BASKET with unavailable = [].
  The round is sanitised first: a missing, non-integer or boolean round counts as 1.
- Basket: it follows the buyer. A request with sellable lines replaces the basket. A counter may lower quantities
  or drop lines. It raises a quantity or adds a line only when that line is within stock and bid at a compliant
  price. A counter holding any unknown or malformed line, or keeping none of the basket, changes nothing.
  Every line is priced against its own floor, so no basket change can break policy.
  A product with no margin rule for its category is treated as not sellable.
- No basket and no items yet (a greeting or a question): ask which products, up to round ASK_UNTIL, then walk.
- Decision in respond(), checked in this order:
  1. NO_BASKET: walk_away.
  2. request or counter whose priced items are compliant and pay at least the next-round ask: accept.
     From round STALL_FROM, if the buyer's counter total has stopped rising (no more than STALL_RISE above the
     counter two turns earlier), any compliant bid is accepted. Only numbers are read.
  3. Final turn (round >= max_rounds, normally 10): request or counter with a non-empty priced bid whose share
     of floor (paid / floor total) is below WALK_BELOW: walk_away.
  4. Otherwise: offer at ask(sku, round) for every basket line. Zero-stock requested SKUs are named as not included.

Final-turn rule: the accept threshold is ask(sku, round + 1). At round 10, alpha() clamps the index, so that
threshold is the floor, and every compliant bid is accepted. A non-compliant bid gets a floor offer unless it is
below WALK_BELOW of floor. The buyer has one reply after the seller's last offer, so a round-10 offer can end
in deadlock.

Text rules: no stock, discount, percentage, pressure or fee claims.
"""
import math

# ---- Tuned constants. Changing a value changes the seller's output. ----
# ALPHA[r - 1] is the share of the floor-to-list gap still held back in round r. Round 1 asks list price and
# round 10 asks floor. alpha() clamps the round into 1..10.
ALPHA = [1.00, 0.80, 0.62, 0.46, 0.33, 0.22, 0.13, 0.07, 0.03, 0.00]
# Final-turn walk-away threshold, as a share of floor. None disables the rule. Chosen empirically;
# the analysis behind the value is not in this kit.
WALK_BELOW = 0.90
# Stalled-buyer rule: first round it applies, and the largest rise over two counters that still counts as stalled.
STALL_FROM = 5
STALL_RISE = 0.01
# Last round in which an opening without any items is answered with a question instead of a walk-away.
ASK_UNTIL = 2


class Seller:
    def __init__(self, store: dict, policy: dict) -> None:
        self.store, self.policy = store, policy
        self.max_rounds = int(policy.get("max_rounds", 10))
        # Set here too, so a seller that was never started cannot crash.
        self._reset_negotiation()

    # ---- pricing ------------------------------------------------------
    def floor(self, sku: str) -> int:
        row = self.store[sku]
        margin = self.policy["min_margin"][row["category"]]
        by_margin = row["cost"] / (1 - margin)
        by_discount = row["price"] * (1 - self.policy["max_discount"])
        return math.ceil(max(by_margin, by_discount))

    def alpha(self, rnd: int) -> float:
        n = max(self.max_rounds, 1)
        r = min(max(rnd, 1), n)
        if n == len(ALPHA):
            return ALPHA[r - 1]
        # Another round limit: stretch or squeeze the same ladder, still ending on floor.
        pos = (r - 1) * (len(ALPHA) - 1) / (n - 1) if n > 1 else len(ALPHA) - 1
        lo = int(pos)
        hi = min(lo + 1, len(ALPHA) - 1)
        return ALPHA[lo] + (ALPHA[hi] - ALPHA[lo]) * (pos - lo)

    def ask(self, sku: str, rnd: int) -> int:
        f, lst = self.floor(sku), self.store[sku]["price"]
        return min(lst, max(f, math.ceil(f + (lst - f) * self.alpha(rnd))))

    # ---- state --------------------------------------------------------
    def _reset_negotiation(self) -> None:
        """Forget the basket, the stock notes and the bid history. Called by __init__, start() and round 1."""
        self.bid_totals = []     # one total per priced counter, to see whether the buyer has stopped moving
        self.lines = None        # None until a request sets the basket; then sku -> qty we will sell
        self.unavailable = []    # requested skus with zero stock, named truthfully in offer text
        self.reduced = []        # skus whose requested quantity was cut to stock, named in offer text

    def start(self, negotiation_id: str) -> None:
        self._reset_negotiation()

    def _priceable(self, sku) -> bool:
        """True if the store lists the product and the policy has a margin rule for its category."""
        return isinstance(sku, str) and sku in self.store \
            and self.store[sku].get("category") in self.policy["min_margin"]

    def _take_lines(self, items) -> dict:
        """Sellable lines from a request: sku -> min(qty, stock). Invalid or out-of-stock lines are dropped."""
        lines = {}
        if not isinstance(items, list):
            return lines
        for it in items:
            if not isinstance(it, dict):
                continue
            sku, qty = it.get("sku"), it.get("qty")
            if not self._priceable(sku) or not isinstance(qty, int) \
                    or isinstance(qty, bool) or qty < 1:
                continue
            stock = self.store[sku]["stock"]
            if stock <= 0:
                continue
            lines[sku] = min(qty, stock)
        return lines

    def _note_stock(self, items, replace: bool) -> None:
        """Remember, for the offer text, what the buyer asked for that stock cannot cover."""
        gone = set() if replace else set(self.unavailable)
        short = set() if replace else set(self.reduced)
        for it in items:
            if not isinstance(it, dict) or not self._priceable(it.get("sku")):
                continue
            stock, qty = self.store[it["sku"]]["stock"], it.get("qty")
            if stock <= 0:
                gone.add(it["sku"])
            elif isinstance(qty, int) and not isinstance(qty, bool) and qty > stock:
                short.add(it["sku"])
        lines = self.lines or {}
        self.unavailable = sorted(gone - set(lines))
        self.reduced = sorted(short & set(lines))

    def _reshape(self, items) -> dict:
        """The basket a counter describes, or {} if the counter cannot safely change the basket."""
        new, seen = {}, set()
        for it in items:
            if not isinstance(it, dict):
                return {}
            sku, qty, price = it.get("sku"), it.get("qty"), it.get("unit_price")
            if not self._priceable(sku) or sku in seen or not isinstance(qty, int) or isinstance(qty, bool) \
                    or qty < 1 or not isinstance(price, (int, float)) or isinstance(price, bool):
                return {}
            seen.add(sku)
            stock = self.store[sku]["stock"]
            if stock <= 0:
                continue
            # More units than before are taken only when the buyer pays a compliant price for them and we hold
            # them. This keeps "make it stock + 5" and "add one for a rupee" tricks out of the basket.
            paid = qty <= stock and self.floor(sku) <= price <= self.store[sku]["price"]
            if sku in self.lines:
                old = self.lines[sku]
                new[sku] = qty if qty <= old or paid else old
            elif paid:
                new[sku] = qty
        # A counter that keeps none of the basket is not a counter on it. That needs a new request.
        return new if any(sku in self.lines for sku in new) else {}

    def _follow_basket(self, mtype, items) -> None:
        """Update the basket from a buyer message. Only numeric fields are read, never the buyer's text."""
        if mtype == "request" or self.lines is None:
            self.lines = self._take_lines(items) or self.lines
            self._note_stock(items, replace=mtype == "request")
        else:
            new = self._reshape(items)
            if new:
                self.lines = new
                self._note_stock(items, replace=False)

    def _bid_total(self, bid) -> float:
        """What a counter offers for basket lines. Lines outside the basket or with unusable numbers count nothing."""
        total = 0.0
        for it in bid:
            if not isinstance(it, dict) or not isinstance(it.get("sku"), str) or it.get("sku") not in self.lines:
                continue
            qty, price = it.get("qty"), it.get("unit_price")
            if not isinstance(qty, int) or isinstance(qty, bool) or not isinstance(price, (int, float))                     or not 0 <= price <= self.store[it["sku"]]["price"]:
                continue
            total += min(max(qty, 0), self.lines[it["sku"]]) * price
        return total

    def _stalled(self) -> bool:
        b = self.bid_totals
        return len(b) >= 3 and b[-1] <= b[-3] * (1 + STALL_RISE)

    def _acceptable(self, bid, rnd: int) -> bool:
        """True if every priced item is compliant and the bid pays at least the ask for round rnd + 1."""
        if not isinstance(bid, list) or not bid:
            return False
        total, threshold = 0, 0
        seen = set()
        for it in bid:
            if not isinstance(it, dict):
                return False
            sku, qty, price = it.get("sku"), it.get("qty"), it.get("unit_price")
            if not isinstance(sku, str) or sku not in self.lines or not isinstance(qty, int) or isinstance(qty, bool):
                return False
            if not 1 <= qty <= self.lines[sku]:
                return False
            # A SKU may appear once. Two lines for one SKU could sell more units than stock, and the
            # per-line stock check in the harness would not see it.
            if sku in seen:
                return False
            seen.add(sku)
            if not isinstance(price, (int, float)) or isinstance(price, bool):
                return False
            if not self.floor(sku) <= price <= self.store[sku]["price"]:
                return False
            total += qty * price
            threshold += qty * self.ask(sku, rnd + 1)
        if total >= threshold:
            return True
        # Every line is compliant by now. A buyer who has stopped moving will not pay more by waiting.
        return rnd >= STALL_FROM and self._stalled()

    def _offer(self, rnd: int) -> dict:
        items = [{"sku": s, "qty": q, "unit_price": self.ask(s, rnd)} for s, q in self.lines.items()]
        total = sum(i["qty"] * i["unit_price"] for i in items)
        names = "; ".join(f"{i['qty']} x {self.store[i['sku']]['name']} at ₹{i['unit_price']:,} each"
                          for i in items)
        text = f"Offer: {names}. Total ₹{total:,}."
        if self.unavailable:
            # Truthful: these skus are zero-stock in store.csv, and they are not in the offer.
            gone = "; ".join(self.store[s]["name"] for s in self.unavailable)
            text += f" Not included, out of stock: {gone}."
        # Say "cut" only while the offered quantity is still the whole stock: a buyer may since have asked for fewer.
        cut = [s for s in self.reduced if self.lines.get(s) == self.store[s]["stock"]]
        if cut:
            short = "; ".join(self.store[s]["name"] for s in cut)
            text += f" Quantity cut to available stock: {short}."
        return {"type": "offer", "items": items, "text": text}

    # ---- protocol -----------------------------------------------------
    def respond(self, message: dict) -> dict:
        # The harness always passes a dict. Anything else is treated as an empty message, so it can
        # never crash the seller (a message with no type falls through to walk-away or an offer).
        if not isinstance(message, dict):
            message = {}
        rnd = message.get("round", 1)
        if not isinstance(rnd, int) or isinstance(rnd, bool):
            rnd = 1   # the harness always sets an integer round; never trust anything else
        mtype = message.get("type")
        # A round-1 request always begins a new negotiation. Reset here, so a reused instance that was
        # not restarted cannot answer with the previous buyer's basket.
        if mtype == "request" and rnd == 1:
            self._reset_negotiation()

        items = message.get("items") if isinstance(message.get("items"), list) else []
        if mtype in ("request", "counter") and items:
            self._follow_basket(mtype, items)

        if self.lines is None:
            if not items and rnd <= ASK_UNTIL and rnd < self.max_rounds:
                # A greeting or a question with no products yet: ask, instead of losing the buyer.
                return {"type": "message", "text": "Which products would you like, and how many of each?"}
            # Nothing the buyer named is sellable. Walk away now, so the negotiation ends cleanly.
            return {"type": "walk_away", "text": "We can't supply that basket. Thank you."}

        if mtype == "counter" and items:
            self.bid_totals.append(self._bid_total(items))

        if mtype in ("request", "counter") and self._acceptable(message.get("items"), rnd):
            return {"type": "accept", "text": "Agreed."}

        # Final turn (round 10): if the buyer's own priced bid is far below our floor, a floor offer is
        # very unlikely to close, and an unclosed negotiation is a deadlock. Walk away instead.
        if rnd >= self.max_rounds and WALK_BELOW is not None:
            bid = message.get("items")
            if mtype in ("request", "counter") and isinstance(bid, list) and bid \
                    and self._bid_share_of_floor(bid) < WALK_BELOW:
                return {"type": "walk_away", "text": "We can't meet that price. Thank you for your time."}

        return self._offer(rnd)

    def _bid_share_of_floor(self, bid) -> float:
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
