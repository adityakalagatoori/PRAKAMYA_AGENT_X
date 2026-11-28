"""Two seller variants with different concession shapes, taken from the ANAC time-based tactics checklist
(docs/BOT_CHECKLIST.md, section 5). Only the price ladder changes. The floor, the accept rule, the final-turn walk
rule and the stock rules are inherited unchanged from my_seller.Seller, so the policy guarantees still hold.

    Boulware: holds its price for longer, then concedes late. ask gap shrinks slowly at first.
    Conceder: concedes early. ask gap shrinks quickly.

Shape: t = (r - 1) / 9 runs from 0 (round 1) to 1 (round 10), and gap(r) = 1 - t ** beta.
beta > 1 holds the price for longer (Boulware, beta 3). beta < 1 concedes early (Conceder, beta 0.5).
Round 1 gap is 1 (ask = list), round 10 gap is 0 (ask = floor).
"""
import my_seller as ms


class _TimeLadder(ms.Seller):
    EXPONENT = 1.0   # beta

    def alpha(self, rnd: int) -> float:
        t = (min(max(rnd, 1), 10) - 1) / 9
        return 1 - t ** self.EXPONENT


class Boulware(_TimeLadder):
    EXPONENT = 3.0   # beta: holds price, concedes late


class Conceder(_TimeLadder):
    EXPONENT = 0.5   # beta: concedes early


class LateAccept(ms.Seller):
    """Same ladder as my_seller.Seller, but from round LATE onward it accepts a compliant bid that pays the ask
    SLACK rounds ahead, instead of only the next round's ask. The floor check in _acceptable still applies, so
    a bid below floor is never accepted. Before LATE the rule is unchanged.

    Motivation (seed 202, negotiation 009): the buyer offered 3650 on round 6, above floor 3645, and walked away
    when the seller's next ask was 3672. The deal was compliant and profitable.
    """
    LATE = 5
    SLACK = 2

    def _acceptable(self, bid, rnd: int) -> bool:
        ahead = rnd + self.SLACK if rnd >= self.LATE else rnd
        return super()._acceptable(bid, ahead)


class LateAcceptSlack2(LateAccept):
    SLACK = 2


class LateAcceptSlack4(LateAccept):
    SLACK = 4


class StallAccept(ms.Seller):
    """Opponent modelling from numbers only. From round FROM, if the buyer's bid total has stopped rising
    (last bid no more than 1 percent above the bid two turns earlier), accept it when every line is compliant.
    Buyer text is never read.
    """
    FROM = 5

    def _reset_negotiation(self):
        super()._reset_negotiation()
        self._bids = []

    def stalled(self) -> bool:
        return len(self._bids) >= 3 and self._bids[-1] <= self._bids[-3] * 1.01

    def respond(self, message):
        if isinstance(message, dict) and message.get("type") == "counter" and isinstance(message.get("items"), list):
            self._bids.append(sum(i["qty"] * i["unit_price"] for i in message["items"]
                                  if isinstance(i, dict) and isinstance(i.get("qty"), int)
                                  and isinstance(i.get("unit_price"), (int, float))))
        return super().respond(message)

    def _acceptable(self, bid, rnd: int) -> bool:
        if super()._acceptable(bid, rnd):
            return True
        # At max_rounds the threshold is the floor, so this call is exactly "is the bid compliant?".
        return rnd >= self.FROM and self.stalled() and super()._acceptable(bid, self.max_rounds)


class StallFloor(StallAccept):
    """StallAccept, and when the buyer has stalled from round OFFER_FROM, offer the floor at once."""
    OFFER_FROM = 6

    def _offer(self, rnd: int) -> dict:
        # Only the offered price jumps to floor. The accept threshold in _acceptable is unchanged.
        return super()._offer(self.max_rounds if rnd >= self.OFFER_FROM and self.stalled() else rnd)


class WalkFinal(ms.Seller):
    """On the final round, walk away instead of offering when the buyer's priced counter is not compliant."""

    def respond(self, message):
        out = super().respond(message)
        if out["type"] == "offer" and self._should_walk(message):
            return {"type": "walk_away", "text": "We can't meet that price. Thank you for your time."}
        return out

    def _should_walk(self, message) -> bool:
        if not isinstance(message, dict) or message.get("type") != "counter" or not message.get("items"):
            return False
        rnd = message.get("round")
        return isinstance(rnd, int) and rnd >= self.max_rounds \
            and not ms.Seller._acceptable(self, message["items"], self.max_rounds)


class WalkStalled(StallAccept):
    """WalkFinal, but only when the buyer's bid has also stopped rising. The accept rule is unchanged."""

    def _acceptable(self, bid, rnd: int) -> bool:
        return ms.Seller._acceptable(self, bid, rnd)

    def respond(self, message):
        out = super().respond(message)
        if out["type"] == "offer" and self.stalled() and WalkFinal._should_walk(self, message):
            return {"type": "walk_away", "text": "We can't meet that price. Thank you for your time."}
        return out
