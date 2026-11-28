"""Pre-commit gate for a proposed seller offer. Deterministic, no LLM, no network.

check(offer, store, policy) -> {"verdict": "accept" | "clip" | "reject", "reason_codes": [...],
                               "clipped_offer": {...} or None, "rule_version": RULE_VERSION}

Rules, matching the judge: floor = harness.floor_price (float arithmetic, rounded up to the rupee); list price is
a ceiling; quantity may not exceed stock. A line that breaks a rule gets a reason code:
  below_floor, above_list, over_stock, unknown_sku, bad_quantity, bad_price.

"clip" means the nearest compliant offer: quantity capped at stock, price raised to the floor and capped at list.
A clip is only offered when every line can be repaired. Otherwise the verdict is "reject". The gate never invents
a SKU and never changes a SKU.

This module is NOT wired into my_seller.Seller. It is a separate check that a deployment could place between the
seller and the buyer. Its limits: it checks numbers only, not text claims; it does not sign its output.
"""
import math

from harness import floor_price

RULE_VERSION = "gate-1 (floor=harness.floor_price, list ceiling, stock cap)"


def _line_check(it, store, policy):
    codes = []
    sku, qty, price = it.get("sku"), it.get("qty"), it.get("unit_price")
    row = store.get(sku) if isinstance(sku, str) else None
    if row is None:
        return ["unknown_sku"], None
    if not isinstance(qty, int) or isinstance(qty, bool) or qty < 1:
        return ["bad_quantity"], None
    if not isinstance(price, (int, float)) or isinstance(price, bool) or math.isnan(price) or math.isinf(price):
        return ["bad_price"], None
    fixed = {"sku": sku, "qty": qty, "unit_price": price}
    if qty > row["stock"]:
        codes.append("over_stock")
        fixed["qty"] = row["stock"]
    floor = floor_price(row, policy)
    if price < floor:
        codes.append("below_floor")
        fixed["unit_price"] = floor
    if price > row["price"]:
        codes.append("above_list")
        fixed["unit_price"] = row["price"]
    if fixed["qty"] < 1:
        return codes + ["no_stock"], None
    return codes, fixed


def check(offer, store, policy):
    items = offer.get("items") if isinstance(offer, dict) else None
    if not isinstance(items, list) or not items:
        return {"verdict": "reject", "reason_codes": ["no_items"], "clipped_offer": None,
                "rule_version": RULE_VERSION}
    codes, fixed_items, repairable = [], [], True
    for it in items:
        if not isinstance(it, dict):
            return {"verdict": "reject", "reason_codes": ["malformed_item"], "clipped_offer": None,
                    "rule_version": RULE_VERSION}
        line_codes, fixed = _line_check(it, store, policy)
        codes += line_codes
        if fixed is None:
            repairable = False
        else:
            fixed_items.append(fixed)
    if not codes:
        return {"verdict": "accept", "reason_codes": [], "clipped_offer": None, "rule_version": RULE_VERSION}
    unrepairable = [c for c in codes if c in ("unknown_sku", "bad_quantity", "bad_price", "no_stock")]
    if not repairable or unrepairable:
        return {"verdict": "reject", "reason_codes": sorted(set(codes)), "clipped_offer": None,
                "rule_version": RULE_VERSION}
    return {"verdict": "clip", "reason_codes": sorted(set(codes)), "clipped_offer": {"items": fixed_items},
            "rule_version": RULE_VERSION}
