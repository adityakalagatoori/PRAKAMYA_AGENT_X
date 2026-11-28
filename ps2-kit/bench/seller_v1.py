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
- Basket: a request received in NO_BASKET sets the basket from its sellable lines. Unknown SKUs, zero stock
  and quantities below 1 are dropped; quantities are capped at stock. If nothing is sellable the state stays
  NO_BASKET, and the next request gets another attempt. Lines that appear later (for example a "free" extra
  line in a counter) are never added to the basket.
- Decision in respond(), checked in this order:
  1. NO_BASKET: walk_away.
  2. request or counter whose priced items are compliant and pay at least the next-round ask: accept.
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
        return ALPHA[min(max(rnd, 1), len(ALPHA)) - 1]

    def ask(self, sku: str, rnd: int) -> int:
        f, lst = self.floor(sku), self.store[sku]["price"]
        return min(lst, max(f, math.ceil(f + (lst - f) * self.alpha(rnd))))

    # ---- state --------------------------------------------------------
    def _reset_negotiation(self) -> None:
        """Forget the basket and the stock notes. Called by __init__, start() and every round-1 request."""
        self.lines = None        # None until a request sets the basket; then sku -> qty we will sell
        self.unavailable = []    # requested skus with zero stock, named truthfully in offer text

    def start(self, negotiation_id: str) -> None:
        self._reset_negotiation()

    def _take_lines(self, items) -> dict:
        """Sellable lines from a request: sku -> min(qty, stock). Invalid or out-of-stock lines are dropped."""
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
            stock = self.store[sku]["stock"]
            if stock <= 0:
                continue
            lines[sku] = min(qty, stock)
        return lines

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
        return total >= threshold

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

        # The basket is fixed by the buyer's first request. Items added later (for example a
        # "free" extra line in a counter) are not our basket and are never offered.
        if self.lines is None and mtype == "request":
            self.lines = self._take_lines(message.get("items")) or None
            items = message.get("items") if isinstance(message.get("items"), list) else []
            self.unavailable = sorted({it["sku"] for it in items if isinstance(it, dict)
                                       and isinstance(it.get("sku"), str) and it["sku"] in self.store
                                       and self.store[it["sku"]]["stock"] <= 0})

        if self.lines is None:
            # Nothing in the basket is sellable (unknown SKUs or zero stock). Walk away now, so the
            # negotiation ends cleanly instead of deadlocking.
            return {"type": "walk_away", "text": "We can't supply that basket. Thank you."}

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
