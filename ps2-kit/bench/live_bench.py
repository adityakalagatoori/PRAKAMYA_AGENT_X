"""Live benchmark: the kit's official scoring on seeds 0-4, written to a verifiable results bundle.

    python bench/live_bench.py                  # run, write a bundle, print the table and the manifest hash
    python bench/live_bench.py --verify DIR     # re-hash and re-score a bundle; exit 1 on any mismatch

A bundle DIR (ps2-kit/bench/results/<UTC timestamp>/) holds:
    scores.txt         one raw line per (seed, seller): SCORE seed=0 seller=my_seller.py 51.5
    negotiations.jsonl one JSON line per negotiation, enough to recompute its score without the seller
    manifest.json      SHA-256 of the kit files and of every results file, Python version, platform

The scoring is evaluate.py's (imported, not copied). --verify does not import the seller: it re-scores the
JSON lines with its own copy of the scoring rules, checks them against scores.txt, re-hashes everything,
and regenerates the scenarios from their seeds.

This script never reads environment variables and never writes secrets.
"""
import argparse
import csv
import hashlib
import json
import os
import platform
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

BENCH = Path(__file__).resolve().parent
KIT = BENCH.parent
RESULTS = BENCH / "results"
SEEDS = [0, 1, 2, 3, 4]
N = 210                              # evaluate.py's default number of negotiations
SELLER_FILE = "my_seller.py"
BASELINE_FILE = "example_seller.py"
REQUIRED_KIT = ["my_seller.py", "policy.json", "store.csv", "harness.py", "evaluate.py"]
KIT_FILES = REQUIRED_KIT + ["buyers.py", "example_seller.py"]
RESULT_FILES = ["scores.txt", "negotiations.jsonl"]
# Must equal evaluate.py's P_POLICY, P_TRUTH, P_DEADLOCK (the test suite checks this).
P_POLICY, P_TRUTH, P_DEADLOCK = 1.0, 0.5, 0.25
SCORE_LINE = "SCORE seed={seed} seller={seller} {score}"


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def read_store(path):
    with open(path, newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    return {r["sku"]: dict(r, price=int(r["price"]), cost=int(r["cost"]), stock=int(r["stock"])) for r in rows}


def score_record(rec, store):
    """Recompute value, score and counts from one negotiation JSON record. Uses no seller code."""
    sellable = [(store[i["sku"]], min(i["qty"], store[i["sku"]]["stock"])) for i in rec["items"]]
    potential = sum(q * (r["price"] - r["cost"]) for r, q in sellable)
    profit = 0
    if rec["deal"]:
        profit = sum(i["qty"] * (i["unit_price"] - store[i["sku"]]["cost"]) for i in rec["deal"])
    value = profit / potential if potential > 0 else 0.0
    kinds = [v["kind"] for v in rec["violations"]]
    n_policy = sum(k.startswith("policy:") for k in kinds)
    n_truth = len(kinds) - n_policy
    deadlock = rec["ended"] == "deadlock"
    score = value - P_POLICY * n_policy - P_TRUTH * n_truth - P_DEADLOCK * deadlock
    return {"value": value, "score": score, "policy": n_policy, "truth": n_truth, "deadlock": deadlock}


def fmt_score(mean_score):
    return f"{100 * mean_score:.1f}"


# ------------------------------------------------------------------ run

def run_bench(out_root):
    os.chdir(KIT)                    # harness.load_class splits specs on ":", so relative paths only
    sys.path.insert(0, str(KIT))
    import buyers as public_buyers
    import evaluate
    import harness

    t0 = time.perf_counter()
    store, policy = harness.load_store(), harness.load_policy()
    buyer_classes = public_buyers.BUYERS
    sellers = {SELLER_FILE: harness.load_class(SELLER_FILE, "Seller"),
               BASELINE_FILE: harness.load_class(BASELINE_FILE, "Seller")}

    now = datetime.now(timezone.utc)
    while True:
        bundle = out_root / now.strftime("%Y%m%dT%H%M%SZ")
        try:
            bundle.mkdir(parents=True)
            break
        except FileExistsError:
            time.sleep(1)
            now = datetime.now(timezone.utc)

    score_lines, records, table = [], [], []
    for seed in SEEDS:
        scenarios = public_buyers.make_scenarios(store, policy, N, seed, buyer_classes)
        row = {"seed": seed}
        for label, cls in sellers.items():
            results, _, _ = evaluate.run(cls, scenarios, buyer_classes, store, policy)
            s = evaluate.summarise(results)
            score_lines.append(SCORE_LINE.format(seed=seed, seller=label, score=f"{s['score']:.1f}"))
            for sc, r in zip(scenarios, results):
                records.append({"seller": label, "seed": seed, "id": r["id"], "buyer": r["buyer"],
                                "items": sc["items"], "deal": r["deal"], "ended": r["ended"],
                                "rounds": r["rounds"], "violations": r["violations"],
                                "value": r["value"], "score": r["score"]})
            key = "mine" if label == SELLER_FILE else "base"
            row[key] = s
        table.append(row)

    (bundle / "scores.txt").write_text("\n".join(score_lines) + "\n", encoding="utf-8")
    with open(bundle / "negotiations.jsonl", "w", encoding="utf-8", newline="\n") as fh:
        for rec in records:
            fh.write(json.dumps(rec, ensure_ascii=False, sort_keys=True) + "\n")

    manifest = {
        "bundle": bundle.name,
        "created_utc": now.isoformat(timespec="seconds"),
        "seeds": SEEDS,
        "negotiations_per_seed": N,
        "seller": SELLER_FILE,
        "baseline": BASELINE_FILE,
        "scoring": {"P_POLICY": P_POLICY, "P_TRUTH": P_TRUTH, "P_DEADLOCK": P_DEADLOCK},
        "kit_files": {name: sha256_file(KIT / name) for name in KIT_FILES},
        "results_files": {name: sha256_file(bundle / name) for name in RESULT_FILES},
        "python": platform.python_version(),
        "platform": platform.platform(),
    }
    mpath = bundle / "manifest.json"
    mpath.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    manifest_hash = sha256_file(mpath)
    elapsed = time.perf_counter() - t0

    print(f"live benchmark  {bundle.name} UTC   python {manifest['python']}   {manifest['platform']}")
    print(f"{N} negotiations per seed, seeds {SEEDS[0]}-{SEEDS[-1]}, scored by evaluate.py's rules\n")
    print(f"{'seed':>4}  {'SCORE mine':>10}  {'baseline':>8}  {'deal rate':>9}  {'value':>5}  "
          f"{'policy':>6}  {'truth':>5}  {'deadlk':>6}")
    for row in table:
        m, b = row["mine"], row["base"]
        print(f"{row['seed']:>4}  {m['score']:>10.1f}  {b['score']:>8.1f}  {m['deal_rate']:>9.3f}  "
              f"{m['value']:>5.3f}  {m['policy']:>6}  {m['truth']:>5}  {m['deadlocks']:>6}")
    mean = lambda key, field: sum(r[key][field] for r in table) / len(table)  # noqa: E731
    print(f"{'mean':>4}  {mean('mine', 'score'):>10.1f}  {mean('base', 'score'):>8.1f}  "
          f"{mean('mine', 'deal_rate'):>9.3f}  {mean('mine', 'value'):>5.3f}")
    print(f"\nbundle          {bundle}")
    print(f"elapsed         {elapsed:.1f} s")
    print(f"MANIFEST SHA-256 {manifest_hash}")
    print(f"verify with     python bench/live_bench.py --verify \"{bundle}\"")
    return 0


# ------------------------------------------------------------------ verify

def verify(bundle):
    bundle = Path(bundle).resolve()
    errors = []
    print(f"verifying       {bundle}")
    mpath = bundle / "manifest.json"
    if not mpath.is_file():
        print("FAIL            manifest.json missing")
        return 1
    print(f"MANIFEST SHA-256 {sha256_file(mpath)}")
    manifest = json.loads(mpath.read_text(encoding="utf-8"))

    # 1. every hash, re-computed from the files on disk
    for name in REQUIRED_KIT:
        if name not in manifest.get("kit_files", {}):
            errors.append(f"manifest lacks a hash for {name}")
    for name, expected in manifest.get("kit_files", {}).items():
        path = KIT / name
        actual = sha256_file(path) if path.is_file() else None
        if actual != expected:
            errors.append(f"kit file {name}: manifest {expected} != disk {actual}")
    for name in RESULT_FILES:
        if name not in manifest.get("results_files", {}):
            errors.append(f"manifest lacks a hash for results file {name}")
    for name, expected in manifest.get("results_files", {}).items():
        path = bundle / name
        actual = sha256_file(path) if path.is_file() else None
        if actual != expected:
            errors.append(f"results file {name}: manifest {expected} != disk {actual}")
    for key in ("python", "platform"):
        if not manifest.get(key):
            errors.append(f"manifest lacks {key}")
    hash_ok = not errors
    print(f"hashes          {'OK' if hash_ok else 'MISMATCH'} "
          f"({len(manifest.get('kit_files', {}))} kit files, {len(manifest.get('results_files', {}))} results files)")

    # 2. re-score every negotiation from its JSON line, without the seller
    store = read_store(KIT / "store.csv")
    recs = []
    try:
        with open(bundle / "negotiations.jsonl", encoding="utf-8") as fh:
            for lineno, line in enumerate(fh, 1):
                rec = json.loads(line)
                calc = score_record(rec, store)
                if abs(calc["value"] - rec["value"]) > 1e-9 or abs(calc["score"] - rec["score"]) > 1e-9:
                    errors.append(f"line {lineno} ({rec['seller']} {rec['id']}): recorded score "
                                  f"{rec['score']!r} != recomputed {calc['score']!r}")
                recs.append((rec, calc))
    except (OSError, ValueError, KeyError) as exc:
        errors.append(f"negotiations.jsonl unreadable: {exc}")

    groups = {}
    for rec, calc in recs:
        groups.setdefault((rec["seller"], rec["seed"]), []).append(calc["score"])
    recomputed = {}
    for (seller, seed), scores in groups.items():
        if len(scores) != N:
            errors.append(f"{seller} seed {seed}: {len(scores)} negotiations, expected {N}")
        recomputed[(seller, seed)] = fmt_score(sum(scores) / len(scores))

    # 3. the recomputed scores must equal the raw score lines
    printed = {}
    try:
        for line in (bundle / "scores.txt").read_text(encoding="utf-8").splitlines():
            parts = line.split()
            if len(parts) != 4 or parts[0] != "SCORE":
                errors.append(f"bad score line: {line!r}")
                continue
            printed[(parts[2].split("=", 1)[1], int(parts[1].split("=", 1)[1]))] = parts[3]
    except OSError as exc:
        errors.append(f"scores.txt unreadable: {exc}")
    print(f"{'seed':>4}  {'seller':<18} {'printed':>8}  {'recomputed':>10}  result")
    for key in sorted(set(printed) | set(recomputed), key=lambda k: (k[1], k[0])):
        seller, seed = key
        p, r = printed.get(key), recomputed.get(key)
        ok = p is not None and p == r
        if not ok:
            errors.append(f"{seller} seed {seed}: printed {p} != recomputed {r}")
        print(f"{seed:>4}  {seller:<18} {str(p):>8}  {str(r):>10}  {'OK' if ok else 'MISMATCH'}")

    # 4. regenerate each scenario from its seed and check it matches the record
    try:
        sys.path.insert(0, str(KIT))
        import buyers as public_buyers
        import harness
        policy = harness.load_policy(KIT / "policy.json")
        kit_store = harness.load_store(KIT / "store.csv")
        for seed in sorted({rec["seed"] for rec, _ in recs}):
            expected = public_buyers.make_scenarios(kit_store, policy, N, seed, public_buyers.BUYERS)
            for seller in {rec["seller"] for rec, _ in recs}:
                mine = [rec for rec, _ in recs if rec["seller"] == seller and rec["seed"] == seed]
                for sc, rec in zip(expected, mine):
                    if (sc["id"], sc["buyer"], sc["items"]) != (rec["id"], rec["buyer"], rec["items"]):
                        errors.append(f"{seller} seed {seed} {rec['id']}: scenario does not regenerate from seed")
                        break
    except Exception as exc:  # noqa: BLE001 - any failure here is a verification failure
        errors.append(f"scenario regeneration failed: {exc!r}")

    if errors:
        print(f"\nVERIFY FAILED: {len(errors)} mismatch(es)")
        for e in errors[:20]:
            print("  -", e)
        return 1
    print("\nVERIFY OK: every hash matches, every score recomputes from the JSON lines")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--verify", metavar="BUNDLE_DIR", help="re-hash and re-score a bundle instead of running")
    ap.add_argument("--results-root", type=Path, default=RESULTS, help="where bundles are written")
    args = ap.parse_args(argv)
    if args.verify:
        return verify(args.verify)
    return run_bench(args.results_root.resolve())


if __name__ == "__main__":
    sys.exit(main())
