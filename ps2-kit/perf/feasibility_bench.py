"""Feasibility measurements (tasks 1-4). Writes perf/results/feasibility_results.json.

Run from anywhere:
    python perf/feasibility_bench.py

Uses the REAL seller (my_seller.Seller), the REAL harness (harness.run_negotiation) and the REAL demo
ledger (demo_scenarios.run_one / commit_sale). Buyers are the locally simulated DemoBuyer.
Backend timing starts demo_server:app with uvicorn on port 8002 and stops it afterwards.
outputs/audit.jsonl is appended to by the server; its bytes are restored after the backend test.
"""
import json
import math
import os
import platform
import random
import socket
import statistics
import subprocess
import sys
import tempfile
import threading
import time
import tracemalloc
import urllib.error
import urllib.request
import gc
import datetime as dt
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from importlib.metadata import version

HERE = os.path.dirname(os.path.abspath(__file__))
KIT = os.path.dirname(HERE)
sys.path.insert(0, KIT)

import demo_scenarios as ds  # noqa: E402
from demo_buyers import DemoBuyer  # noqa: E402
from harness import run_negotiation  # noqa: E402
from my_seller import Seller  # noqa: E402

STORE, POLICY = ds.STORE, ds.POLICY
LIST, NAMES = ds.LIST, ds.NAMES
PERSONAS = ["fair", "hard", "manipulator", "strategic"]
PORT = 8002
BASE = f"http://127.0.0.1:{PORT}"
RESULTS = os.path.join(HERE, "results", "feasibility_results.json")


def pct(xs, p):
    """Nearest-rank percentile."""
    s = sorted(xs)
    return s[max(0, math.ceil(p / 100 * len(s)) - 1)]


def make_basket(rng, pool):
    size = rng.choice([1, 2, 3])
    return [{"sku": s, "qty": rng.choice([1, 2])} for s in rng.sample(pool, size)]


NORMAL_POOL = sorted(s for s, r in STORE.items() if r["stock"] > 0)
HOT_POOL = sorted(s for s, r in STORE.items() if 1 <= r["stock"] <= 2)


# ---------- Task 1: concurrency on the demo ledger --------------------------------------------
def concurrency_level(level, per_thread, pool, label, seed=1):
    ds.reset_inventory()

    def worker(t):
        rng = random.Random(seed * 100_000 + t)
        out = []
        for k in range(per_thread):
            basket = make_basket(rng, pool)
            persona = PERSONAS[rng.randrange(len(PERSONAS))]
            share = rng.uniform(0.75, 1.0)
            out.append(ds.run_one(persona, basket, share, seed=seed * 1000 + t * per_thread + k,
                                  neg_id=f"{label}-{level}-{t}-{k}"))
        return out

    t0 = time.perf_counter()
    with ThreadPoolExecutor(max_workers=level) as ex:
        futs = [ex.submit(worker, t) for t in range(level)]
        rows = [r for f in futs for r in f.result()]
    wall = time.perf_counter() - t0

    sold = Counter()
    for r in rows:
        if r["deal"]:
            for i in r["deal"]:
                sold[i["sku"]] += i["qty"]
    available = dict(ds.AVAILABLE)
    per_sku = {s: {"catalogue_stock": STORE[s]["stock"], "units_sold": sold.get(s, 0),
                   "available_after": available[s]} for s in STORE}
    oversold = sum(max(0, sold.get(s, 0) - STORE[s]["stock"]) for s in STORE)
    ledger_consistent = all(available[s] == STORE[s]["stock"] - sold.get(s, 0) for s in STORE)
    deals = sum(1 for r in rows if r["deal"])
    units = sum(sold.values())
    return {
        "label": label, "threads": level, "negotiations_per_thread": per_thread,
        "negotiations": len(rows), "deals_closed": deals,
        "voided_stock_taken": sum(r["ended"] == "void_stock_taken" for r in rows),
        "units_sold_total": units, "catalogue_units_total": sum(r["stock"] for r in STORE.values()),
        "oversold_units": oversold,
        "min_available_stock": min(available.values()),
        "negative_available_skus": sum(1 for v in available.values() if v < 0),
        "skus_sold_out": sum(1 for s in STORE if STORE[s]["stock"] > 0 and available[s] == 0),
        "ledger_consistent_with_sales": ledger_consistent,
        "units_per_deal": units / deals if deals else None,
        "wall_seconds": wall, "negotiations_per_second": len(rows) / wall,
        "per_sku_sold_out": sorted(s for s in STORE if STORE[s]["stock"] > 0 and available[s] == 0),
        "per_sku": per_sku,
    }


def block_concurrency():
    out = []
    for level in (8, 16, 32):
        out.append(concurrency_level(level, 25, NORMAL_POOL, "normal"))
    for level in (8, 16, 32):
        out.append(concurrency_level(level, 25, HOT_POOL, "hot"))
    ds.reset_inventory()
    return out


# ---------- Task 2: seller latency ------------------------------------------------------------
RESPOND_NS = []


class TimedSeller(Seller):
    def respond(self, message):
        t = time.perf_counter_ns()
        try:
            return super().respond(message)
        finally:
            RESPOND_NS.append(time.perf_counter_ns() - t)


def block_seller_latency(n=600):
    neg_ns, outcomes, violations = [], Counter(), 0
    rng = random.Random(7)
    skus = NORMAL_POOL
    RESPOND_NS.clear()
    for i in range(n):
        view = {s: dict(r) for s, r in STORE.items()}   # fresh, uncommitted catalogue per negotiation
        basket = make_basket(rng, skus)
        persona = PERSONAS[i % len(PERSONAS)]
        buyer = DemoBuyer(persona, basket, LIST, NAMES, rng.uniform(0.75, 1.0), seed=i)
        t = time.perf_counter_ns()
        res = run_negotiation(TimedSeller(view, POLICY), buyer, view, POLICY, f"lat-{i}")
        neg_ns.append(time.perf_counter_ns() - t)
        outcomes[res["ended"]] += 1
        violations += len(res["violations"])
    calls = list(RESPOND_NS)
    return {
        "negotiations": n, "respond_calls": len(calls),
        "respond_calls_per_negotiation_mean": len(calls) / n,
        "respond_us": {"p50": pct(calls, 50) / 1e3, "p95": pct(calls, 95) / 1e3,
                       "p99": pct(calls, 99) / 1e3, "mean": statistics.mean(calls) / 1e3,
                       "max": max(calls) / 1e3},
        "negotiation_ms": {"p50": pct(neg_ns, 50) / 1e6, "p95": pct(neg_ns, 95) / 1e6,
                           "p99": pct(neg_ns, 99) / 1e6, "mean": statistics.mean(neg_ns) / 1e6,
                           "max": max(neg_ns) / 1e6},
        "negotiation_cpu_total_seconds": sum(neg_ns) / 1e9,
        "outcomes": dict(outcomes), "violations_recorded_by_harness": violations,
    }


# ---------- Task 3: backend latency ------------------------------------------------------------
def port_open(port):
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


def port_bindable(port):
    with socket.socket() as s:
        try:
            s.bind(("127.0.0.1", port))
            return True
        except OSError:
            return False


def http(url, method="POST", headers=None, timeout=30):
    req = urllib.request.Request(url, data=b"" if method == "POST" else None, method=method,
                                 headers=headers or {})
    t = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            code, body = r.status, r.read()
    except urllib.error.HTTPError as e:
        code, body = e.code, e.read()
    return code, body, (time.perf_counter() - t) * 1e3


def block_backend(n=30):
    if port_open(PORT):
        raise RuntimeError(f"port {PORT} already in use; aborting")
    audit = os.path.join(KIT, "outputs", "audit.jsonl")
    audit_before = open(audit, "rb").read() if os.path.exists(audit) else None
    log = tempfile.TemporaryFile()
    t_start = time.perf_counter()
    proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "demo_server:app", "--port", str(PORT)],
                            cwd=KIT, stdout=log, stderr=subprocess.STDOUT)
    try:
        startup = None
        deadline = time.time() + 60
        while time.time() < deadline:
            try:
                code, _, _ = http(f"{BASE}/api/health", method="GET", timeout=2)
                if code == 200:
                    startup = (time.perf_counter() - t_start) * 1e3
                    break
            except (urllib.error.URLError, ConnectionError, OSError):
                time.sleep(0.1)
        if startup is None:
            raise RuntimeError("server did not become healthy within 60 s")

        url = f"{BASE}/api/scenarios/profitable_deal/run"
        ok_hdr = {"X-Demo-Client": "1"}
        times, codes, endeds = [], [], []
        for _ in range(n):
            code, body, ms = http(url, headers=ok_hdr)
            codes.append(code)
            times.append(ms)
            if code == 200:
                endeds.append(json.loads(body)["ended"])
        code_nohdr, body_nohdr, ms_nohdr = http(url, headers={})
    finally:
        proc.terminate()
        try:
            rc = proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            proc.kill()
            rc = proc.wait()
    time.sleep(0.5)
    port_free_bind = port_bindable(PORT)
    try:
        http(f"{BASE}/api/health", method="GET", timeout=2)
        still_answering = True
    except (urllib.error.URLError, ConnectionError, OSError):
        still_answering = False
    # Restore outputs/audit.jsonl and measure what the server appended for these requests.
    audit_after = open(audit, "rb").read() if os.path.exists(audit) else None
    appended = b""
    if audit_before is None:
        if audit_after is not None:
            os.remove(audit)
    else:
        appended = audit_after[len(audit_before):] if audit_after and audit_after.startswith(audit_before) else b""
        with open(audit, "wb") as fh:
            fh.write(audit_before)
    appended_records = appended.count(b"\n")
    log.seek(0)
    server_log_tail = log.read().decode("utf-8", "replace").strip().splitlines()[-3:]
    log.close()
    return {
        "server_startup_ms_to_first_health_200": startup,
        "requests": n, "status_codes": dict(Counter(codes)),
        "ended_values": dict(Counter(endeds)),
        "post_ms": {"p50": pct(times, 50), "p95": pct(times, 95), "p99": pct(times, 99),
                    "mean": statistics.mean(times), "min": min(times), "max": max(times)},
        "no_header_status": code_nohdr, "no_header_body": body_nohdr.decode("utf-8", "replace")[:200],
        "no_header_ms": ms_nohdr,
        "server_exit_code_after_terminate": rc,
        "port_bindable_after_stop": port_free_bind,
        "health_answers_after_stop": still_answering,
        "audit_records_appended_by_run": appended_records,
        "audit_bytes_per_record": (len(appended) / appended_records) if appended_records else None,
        "server_log_tail": server_log_tail,
    }


# ---------- Task 4: memory ----------------------------------------------------------------------
def block_memory(n=100):
    ds.reset_inventory()
    rng = random.Random(3)
    gc.collect()
    tracemalloc.start()
    base_cur, _ = tracemalloc.get_traced_memory()
    tracemalloc.reset_peak()
    rows = []
    for k in range(n):
        basket = make_basket(rng, NORMAL_POOL)
        rows.append(ds.run_one(PERSONAS[k % 4], basket, rng.uniform(0.75, 1.0), seed=900 + k,
                               neg_id=f"mem-{k}"))
    cur, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    ds.reset_inventory()
    return {
        "negotiations": n, "tracemalloc_base_bytes": base_cur,
        "peak_traced_bytes_during_batch": peak,
        "peak_above_base_KiB": (peak - base_cur) / 1024,
        "retained_after_batch_KiB_with_results_held": (cur - base_cur) / 1024,
        "peak_above_base_KiB_per_negotiation": (peak - base_cur) / 1024 / n,
        "note": "tracemalloc adds overhead; this is allocation peak, not process RSS",
    }


def env_info():
    def v(p):
        try:
            return version(p)
        except Exception:
            return None
    return {"python": sys.version.split()[0], "platform": platform.platform(),
            "cpu_count": os.cpu_count(), "fastapi": v("fastapi"), "uvicorn": v("uvicorn")}


def main():
    t0 = time.perf_counter()
    res = {"generated_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
           "env": env_info(), "commands": {
               "concurrency": "python perf/feasibility_bench.py (block_concurrency)",
               "seller_latency": "python perf/feasibility_bench.py (block_seller_latency, n=600)",
               "backend": "python perf/feasibility_bench.py (block_backend, uvicorn demo_server:app --port 8002, 30 POSTs)",
               "memory": "python perf/feasibility_bench.py (block_memory, tracemalloc, 100 negotiations)"}}
    print("1/4 concurrency", flush=True)
    res["concurrency"] = block_concurrency()
    print("2/4 seller latency", flush=True)
    res["seller_latency"] = block_seller_latency(600)
    print("3/4 backend", flush=True)
    res["backend"] = block_backend(30)
    print("4/4 memory", flush=True)
    res["memory"] = block_memory(100)
    res["bench_wall_seconds"] = time.perf_counter() - t0
    os.makedirs(os.path.dirname(RESULTS), exist_ok=True)
    with open(RESULTS, "w", encoding="utf-8") as fh:
        json.dump(res, fh, indent=1, default=str)
    print("wrote", RESULTS)


if __name__ == "__main__":
    main()
