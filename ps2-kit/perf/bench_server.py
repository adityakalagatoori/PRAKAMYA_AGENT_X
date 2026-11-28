"""Task A3: endpoint latency of the local backend, measured over HTTP.

Starts `python -m uvicorn demo_server:app --port 8001` from ps2-kit, times requests with urllib,
samples the server's RSS, then stops the server. NOTE: the server appends every run to
ps2-kit/outputs/audit.jsonl; the caller backs that file up and restores it afterwards.
"""
import json
import os
import statistics
import subprocess
import sys
import time
import urllib.request

import psutil

HERE = os.path.dirname(os.path.abspath(__file__))
KIT = os.path.dirname(HERE)
BASE = "http://127.0.0.1:8001"


def call(path):
    req = urllib.request.Request(BASE + path, method="POST", data=b"")
    t0 = time.perf_counter()
    with urllib.request.urlopen(req, timeout=120) as resp:
        body = resp.read()
        code = resp.status
    return time.perf_counter() - t0, code, len(body)


def pct(v, p):
    v = sorted(v)
    return v[min(len(v) - 1, int(round(p * (len(v) - 1))))]


def stats(v):
    return {"n": len(v), "mean_ms": 1e3 * statistics.mean(v), "p50_ms": 1e3 * pct(v, .5),
            "p95_ms": 1e3 * pct(v, .95), "max_ms": 1e3 * max(v)}


def main():
    env = dict(os.environ, PYTHONUTF8="1")
    proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "demo_server:app", "--port", "8001"],
                            cwd=KIT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env)
    out = {}
    try:
        for _ in range(100):
            try:
                urllib.request.urlopen(BASE + "/api/health", timeout=2).read()
                break
            except Exception:
                time.sleep(0.2)
        ps = psutil.Process(proc.pid)
        out["rss_MB_at_start"] = ps.memory_info().rss / 2**20
        call("/api/reset")
        for _ in range(5):
            call("/api/scenarios/profitable_deal/run?seed=0")
        lat_s, codes = [], set()
        for k in range(100):
            dt_, code, _ = call(f"/api/scenarios/profitable_deal/run?seed={k}")
            lat_s.append(dt_)
            codes.add(code)
        out["POST /api/scenarios/profitable_deal/run"] = stats(lat_s) | {"status_codes": sorted(codes)}
        for _ in range(2):
            call("/api/batch?persona=fair&n=20")
        lat_b, bodies = [], []
        for k in range(30):
            dt_, code, nbytes = call(f"/api/batch?persona=fair&n=20&seed={k + 1}")
            lat_b.append(dt_)
            bodies.append(nbytes)
        out["POST /api/batch?persona=fair&n=20"] = stats(lat_b) | {"mean_response_bytes": statistics.mean(bodies)}
        out["rss_MB_after_load"] = ps.memory_info().rss / 2**20
        with urllib.request.urlopen(BASE + "/api/audit?limit=1", timeout=30) as r:
            out["audit_count_in_memory_after_load"] = json.loads(r.read())["count"]
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
    out["server_stopped"] = proc.poll() is not None
    os.makedirs(os.path.join(HERE, "results"), exist_ok=True)
    with open(os.path.join(HERE, "results", "server_latency.json"), "w") as fh:
        json.dump(out, fh, indent=1)
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
