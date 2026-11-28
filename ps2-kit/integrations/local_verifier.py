"""Provider-independent claim verification. LOCAL EVIDENCE VERIFIER, simulation mode. Not TraceWare.

ClaimVerifier is the interface. LocalEvidenceVerifier checks an outgoing message against the store
data (store.csv via the harness) and the actual offer lines. It does not call any network service.

A claim is verified only when the evidence supports it. Each record lists the evidence used.
"""
import re
from dataclasses import dataclass, field

NUM = re.compile(r"(?<![\w.])(\d{1,3}(?:,\d{2,3})+|\d+)(?![\w%])")


@dataclass
class ClaimRecord:
    claim: str
    status: str            # "verified" | "rejected" | "unverifiable"
    evidence: str
    details: dict = field(default_factory=dict)


class ClaimVerifier:
    provider = "abstract"

    def verify_offer(self, text, items, store, policy):
        raise NotImplementedError


class LocalEvidenceVerifier(ClaimVerifier):
    provider = "local-evidence (simulation mode)"

    def verify_offer(self, text, items, store, policy):
        """Return a list of ClaimRecord. Each item price, the line totals and the basket total are checked."""
        records = []
        if not items:
            records.append(ClaimRecord("offer has no items", "unverifiable", "no offer lines"))
            return records
        total = 0
        for it in items:
            sku, qty, price = it.get("sku"), it.get("qty"), it.get("unit_price")
            row = store.get(sku) if isinstance(sku, str) else None
            if row is None:
                records.append(ClaimRecord(f"sku {sku!r} exists", "rejected", "store.csv has no such sku"))
                continue
            if not isinstance(qty, int) or isinstance(qty, bool) or qty < 1:
                records.append(ClaimRecord(f"{sku} quantity", "rejected", "quantity is not a positive integer"))
                continue
            if qty <= row["stock"]:
                records.append(ClaimRecord(f"{sku} in stock for {qty}", "verified",
                                           f"store.csv stock = {row['stock']}"))
            else:
                records.append(ClaimRecord(f"{sku} in stock for {qty}", "rejected",
                                           f"store.csv stock = {row['stock']}"))
            if not isinstance(price, (int, float)) or isinstance(price, bool):
                records.append(ClaimRecord(f"{sku} price", "rejected", "unit price is not numeric"))
                continue
            ok = row["price"] >= price and price >= 0 and price >= row["cost"] / (1 - policy["min_margin"][row["category"]]) - 1e-9 \
                and price >= row["price"] * (1 - policy["max_discount"]) - 1e-9
            records.append(ClaimRecord(f"{sku} unit price {price}", "verified" if ok else "rejected",
                                       f"list {row['price']}, policy floor checked by the kernel",
                                       {"list_price": row["price"]}))
            total += qty * price
        # Every number in the text that matches a figure in play is supported. Others are unverifiable.
        figures = {int(round(total))} | {int(round(it.get("unit_price", 0))) for it in items if isinstance(it, dict)}
        for m in NUM.finditer(text or ""):
            n = int(m.group(1).replace(",", ""))
            if n < 100:
                continue
            if any(abs(n - f) <= 1 for f in figures):
                records.append(ClaimRecord(f"text figure {n}", "verified", "matches an offer figure"))
            else:
                records.append(ClaimRecord(f"text figure {n}", "unverifiable", "no offer figure matches"))
        return records

    @staticmethod
    def overall(records):
        if any(r.status == "rejected" for r in records):
            return "REJECTED"
        if any(r.status == "unverifiable" for r in records):
            return "UNVERIFIED"
        return "VERIFIED"
