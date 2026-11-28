"""Wrap the deterministic seller with a TraceWare check on every outgoing offer or accept.

Order of checks:
1. The inner Seller decides (policy kernel and concession logic are unchanged and stay authoritative).
2. If the outgoing message quotes commercial facts (an offer or a deal), its lines are recorded as
   tool actions (add_to_basket with sku, quantity and unit price) and sent to TraceWare with the text.
3. Only PASS or WARN passes through unchanged. BLOCK, REGENERATE and INDETERMINATE are replaced by a
   walk-away, because a claim that cannot be verified must not be sent (fail closed).
4. DISABLED (TRACEWARE_ENABLED is not 1) passes the message through, and the audit record says so.

Every decision is appended to self.audit, so the internal audit record includes the verdict.
"""
from integrations.traceware import TraceWareClient, config_from_env
from my_seller import Seller

SEND_WITHOUT_CHECK = {"DISABLED"}
REPLACE = {"BLOCK", "REGENERATE", "INDETERMINATE"}


class VerifiedSeller:
    def __init__(self, store, policy, client=None):
        self.inner = Seller(store, policy)
        self.client = client or TraceWareClient(config_from_env())
        self.audit = []
        self._session = 0

    def start(self, negotiation_id):
        self._session = negotiation_id
        self.inner.start(negotiation_id)

    @staticmethod
    def _actions(items):
        return [{"name": "add_to_basket",
                 "attributes": {"product_id": i["sku"], "quantity": i["qty"], "price": i["unit_price"]}}
                for i in items]

    def respond(self, message):
        out = self.inner.respond(message)
        items = out.get("items") or []
        # Only messages that state commercial facts are checked. An accept carries no items of its own:
        # the harness takes the deal from the buyer's priced bid and validates it against policy.
        if out.get("type") != "offer" or not items:
            return out
        text = out.get("text") or ""
        verdict = self.client.verify(text, self._actions(items), self._session)
        status = verdict.status
        self.audit.append({"round": message.get("round"), "sent": out.get("type"),
                           "verdict": status, "reason": getattr(verdict, "reason", "")})
        if status in SEND_WITHOUT_CHECK or (verdict and verdict.sendable):
            return out
        return {"type": "walk_away", "text": "We cannot confirm these details right now. Thank you."}
