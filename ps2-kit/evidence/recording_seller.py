"""RecordingSeller: wraps my_seller.Seller, returns its messages unchanged, and writes a chained record for each.

    from evidence.recording_seller import RecordingSeller
    seller = RecordingSeller(store, policy, log_path="decisions.jsonl")   # log_path is optional
    result = harness.run_negotiation(seller, buyer, store, policy, neg_id)
    seller.records                                                        # the chained records

Respond() returns exactly the object the wrapped seller returned. The wrapper only reads it. A record is
built after the seller has answered, so the wrapper cannot change a message the buyer receives. The
floor formula here is a copy of my_seller.Seller.floor. A test checks that the two agree on every line.
The design, the chaining and the limits are in evidence/__init__.py. Verify with evidence/verify.py,
which does not use this module or my_seller.py.
"""
import copy
import json
import math
import sys
from pathlib import Path

_ROOT = str(Path(__file__).resolve().parent.parent)
if _ROOT not in sys.path:   # so that `import my_seller` works when this file is run from elsewhere
    sys.path.insert(0, _ROOT)

import my_seller  # noqa: E402  (the seller being recorded; this module never edits it)
from evidence.verify import GENESIS, body_hash, canonical, sha256_hex  # noqa: E402


def _is_num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def _plain(obj):
    """A JSON-safe deep copy, so that later mutation of a message cannot change the record."""
    return json.loads(json.dumps(copy.deepcopy(obj), default=str))


class RecordingSeller:
    def __init__(self, store, policy, inner=None, log_path=None):
        self.store, self.policy = store, policy
        self._inner = inner if inner is not None else my_seller.Seller(store, policy)
        self._log_path = log_path
        self._negotiation_id = None
        self.records = []

    # ---- seller protocol (what the harness calls) ----------------------
    def start(self, negotiation_id):
        self._negotiation_id = negotiation_id
        self._inner.start(negotiation_id)

    def respond(self, message):
        out = self._inner.respond(message)
        self._append(message, out)
        return out

    # ---- records --------------------------------------------------------
    def _floor(self, row):
        # Same formula as my_seller.Seller.floor (float arithmetic, rounded up to the rupee).
        margin = self.policy["min_margin"][row["category"]]
        return math.ceil(max(row["cost"] / (1 - margin), row["price"] * (1 - self.policy["max_discount"])))

    def _line(self, it):
        sku, qty, price = it.get("sku"), it.get("qty"), it.get("unit_price")
        row = self.store.get(sku) if isinstance(sku, str) else None
        line = {"sku": sku, "qty": qty, "unit_price": price, "category": None, "cost": None,
                "list_price": None, "floor": None, "stock": None,
                "margin_ok": False, "discount_ok": False, "list_ok": False, "stock_ok": False}
        if row is None:
            return line
        floor = self._floor(row)
        line.update(category=row["category"], cost=row["cost"], list_price=row["price"], floor=floor,
                    stock=row["stock"])
        if _is_num(price):
            margin_floor = row["cost"] / (1 - self.policy["min_margin"][row["category"]])
            discount_floor = row["price"] * (1 - self.policy["max_discount"])
            line["margin_ok"] = price >= margin_floor
            line["discount_ok"] = price >= discount_floor
            line["list_ok"] = price <= row["price"]
        if isinstance(qty, int) and not isinstance(qty, bool):
            line["stock_ok"] = qty <= row["stock"]
        # Binding constraint (M4): which rule the line's price or quantity sits on. Checked in this order.
        if _is_num(price) and price == floor:
            line["binding"] = "floor"
        elif _is_num(price) and price == row["price"]:
            line["binding"] = "list"
        elif isinstance(qty, int) and not isinstance(qty, bool) and qty == row["stock"]:
            line["binding"] = "stock"
        else:
            line["binding"] = "ladder"
        return line

    def _append(self, message, out):
        mtype = out.get("type") if isinstance(out, dict) else None
        in_type = message.get("type") if isinstance(message, dict) else None
        if mtype == "offer":
            basis, items = "offer_items", out.get("items")
        elif mtype == "accept" and in_type in ("request", "counter"):
            basis, items = "buyer_bid", message.get("items")
        else:
            basis, items = "none", []
        lines = [self._line(it) if isinstance(it, dict) else {"sku": None, "qty": None, "unit_price": None,
                                                              "raw": _plain(it)}
                 for it in (items if isinstance(items, list) else [])]
        body = {
            "index": len(self.records),
            "negotiation_id": self._negotiation_id,
            "round": message.get("round") if isinstance(message, dict) else None,
            "type": mtype,
            "basis": basis,
            "message_sha256": sha256_hex(_plain(out)),
            "lines": lines,
            "prev_hash": self.records[-1]["hash"] if self.records else GENESIS,
        }
        rec = dict(body, hash=body_hash(body))
        self.records.append(rec)
        if self._log_path is not None:
            with open(self._log_path, "a", encoding="utf-8") as fh:
                fh.write(canonical(rec).decode("utf-8") + "\n")
        return rec
