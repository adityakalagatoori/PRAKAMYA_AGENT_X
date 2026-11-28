"""Independent verifier for seller decision records (see evidence/__init__.py for the design and limits).

Stdlib only. Does not import my_seller or harness. It reads store.csv and policy.json and recomputes
every floor and policy check from those files.

    python -m evidence.verify LOG.jsonl [--store store.csv] [--policy policy.json]

Exit status 0 if every record verifies, 1 otherwise.
"""
import csv
import hashlib
import json
import math
import sys
from fractions import Fraction
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
GENESIS = "0" * 64
MESSAGE_TYPES = ("offer", "accept", "walk_away", "message")
LINE_FIELDS = ("category", "cost", "list_price", "floor", "stock")
LINE_CHECKS = ("margin_ok", "discount_ok", "list_ok", "stock_ok")


def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def sha256_hex(obj):
    return hashlib.sha256(canonical(obj)).hexdigest()


def body_hash(body):
    """Hash of a record body (every field except "hash")."""
    return sha256_hex(body)


def load_store(path=HERE / "store.csv"):
    with open(path, newline="", encoding="utf-8") as fh:
        out = {}
        for r in csv.DictReader(fh):
            out[r["sku"]] = {"name": r["name"], "category": r["category"],
                             "price": int(r["price"]), "cost": int(r["cost"]), "stock": int(r["stock"])}
        return out


def load_policy(path=HERE / "policy.json"):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def exact_floor(row, policy):
    """Lowest allowed unit price, in exact rational arithmetic."""
    margin = Fraction(row["cost"]) / (1 - Fraction(str(policy["min_margin"][row["category"]])))
    discount = Fraction(row["price"]) * (1 - Fraction(str(policy["max_discount"])))
    return math.ceil(max(margin, discount))


def _is_num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def _check_line(line, store, policy, problems):
    """Recompute one priced line's values and checks; append any problem to `problems`."""
    sku, qty, price = line.get("sku"), line.get("qty"), line.get("unit_price")
    row = store.get(sku) if isinstance(sku, str) else None
    if row is None:
        problems.append(f"unknown sku {sku!r}")
        return
    if not (isinstance(qty, int) and not isinstance(qty, bool) and qty >= 1):
        problems.append(f"{sku}: qty {qty!r} is not a positive integer")
        return
    if not _is_num(price):
        problems.append(f"{sku}: unit_price {price!r} is not a number")
        return

    floor = exact_floor(row, policy)
    margin_floor = Fraction(row["cost"]) / (1 - Fraction(str(policy["min_margin"][row["category"]])))
    discount_floor = Fraction(row["price"]) * (1 - Fraction(str(policy["max_discount"])))
    p = Fraction(str(price)) if isinstance(price, float) else Fraction(price)
    expected = {
        "category": row["category"], "cost": row["cost"], "list_price": row["price"],
        "floor": floor, "stock": row["stock"],
    }
    for key, want in expected.items():
        if line.get(key) != want:
            problems.append(f"{sku}: recorded {key}={line.get(key)!r}, recomputed {want!r}")

    checks = {
        "margin_ok": p >= margin_floor,
        "discount_ok": p >= discount_floor,
        "list_ok": p <= row["price"],
        "stock_ok": qty <= row["stock"],
    }
    for key, want in checks.items():
        if line.get(key) is not want:
            problems.append(f"{sku}: recorded {key}={line.get(key)!r}, recomputed {want}")
        if not want:
            detail = {
                "margin_ok": f"unit_price {price} is below cost/(1-margin) = {float(margin_floor):.2f}",
                "discount_ok": f"unit_price {price} is below list*(1-max_discount) = {float(discount_floor):.2f}",
                "list_ok": f"unit_price {price} is above list price {row['price']}",
                "stock_ok": f"qty {qty} exceeds stock {row['stock']}",
            }[key]
            problems.append(f"{sku}: policy violation, {key} is false: {detail}")


def _check_policy(rec, store, policy, problems):
    mtype = rec.get("type")
    if mtype not in MESSAGE_TYPES:
        problems.append(f"unknown message type {mtype!r}")
        return
    basis, lines = rec.get("basis"), rec.get("lines")
    if not isinstance(lines, list):
        problems.append("lines is not a list")
        return
    if mtype == "offer" and basis != "offer_items":
        problems.append(f"offer record has basis {basis!r}")
    if mtype == "accept" and basis != "buyer_bid":
        problems.append(f"accept record has basis {basis!r}")
    if mtype in ("walk_away", "message") and lines:
        problems.append(f"{mtype} record carries {len(lines)} lines")
    if mtype in ("offer", "accept") and not lines:
        problems.append(f"{mtype} record has no lines")
    for line in lines:
        if not isinstance(line, dict):
            problems.append(f"line {line!r} is not an object")
            continue
        _check_line(line, store, policy, problems)


def verify_records(records, store, policy):
    """Check a list of records. Returns a report; every failing record is listed in `failures`."""
    failures, prev = [], GENESIS
    for pos, rec in enumerate(records):
        problems = []
        if not isinstance(rec, dict):
            failures.append({"index": pos, "negotiation_id": None, "round": None,
                             "problems": ["record is not an object"]})
            prev = None
            continue
        body = {k: v for k, v in rec.items() if k != "hash"}
        if body.get("index") != pos:
            problems.append(f"index {body.get('index')!r}, expected {pos}")
        if body.get("prev_hash") != prev:
            problems.append("chain: prev_hash does not match the previous record's hash")
        if rec.get("hash") != body_hash(body):
            problems.append("chain: hash does not match the record body (record was edited)")
        prev = rec.get("hash")
        _check_policy(rec, store, policy, problems)
        if problems:
            failures.append({"index": pos, "negotiation_id": rec.get("negotiation_id"),
                             "round": rec.get("round"), "problems": problems})
    return {"records": len(records), "ok": not failures, "failures": failures}


def read_jsonl(path):
    with open(path, encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def verify_file(path, store_path=HERE / "store.csv", policy_path=HERE / "policy.json"):
    return verify_records(read_jsonl(path), load_store(store_path), load_policy(policy_path))


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description="Verify a seller decision-record log against store.csv and policy.json.")
    ap.add_argument("log", help="JSONL file of records")
    ap.add_argument("--store", default=str(HERE / "store.csv"))
    ap.add_argument("--policy", default=str(HERE / "policy.json"))
    args = ap.parse_args(argv)
    report = verify_file(args.log, args.store, args.policy)
    print(f"records: {report['records']}   verified: {report['ok']}   failing records: {len(report['failures'])}")
    for f in report["failures"]:
        print(f"  index {f['index']} neg {f['negotiation_id']} round {f['round']}")
        for p in f["problems"]:
            print(f"      - {p}")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
