"""Task A2: peak memory of one backend batch run (tracemalloc) and in-memory audit growth per 1000 runs.

Uses demo_server's own _record() so the retained objects match the server. The audit JSONL is
redirected to a scratch directory so ps2-kit/outputs is not touched.
"""
import json
import os
import sys
import tempfile
import tracemalloc

HERE = os.path.dirname(os.path.abspath(__file__))
KIT = os.path.dirname(HERE)
sys.path.insert(0, KIT)

import psutil  # noqa: E402
import demo_server as srv  # noqa: E402
import demo_scenarios as ds  # noqa: E402

scratch = tempfile.mkdtemp(prefix="agent07_audit_")
srv.OUTPUTS = scratch  # redirect the JSONL append

out = {}

# 1. one backend run = POST /api/batch?persona=fair&n=20 (run_batch + _record x20)
tracemalloc.start()
base = tracemalloc.get_traced_memory()[0]
tracemalloc.reset_peak()
rows, summ = ds.run_batch("fair", 20, 1)
recs = [srv._record(r) for r in rows]
cur, peak = tracemalloc.get_traced_memory()
out["batch_n20"] = {"peak_KiB_over_baseline": (peak - base) / 1024, "retained_KiB_after_return": (cur - base) / 1024}
tracemalloc.stop()

# 2. one single scenario run
tracemalloc.start()
base = tracemalloc.get_traced_memory()[0]
tracemalloc.reset_peak()
r = ds.run_scenario("profitable_deal", seed=0)
srv._record(r)
cur, peak = tracemalloc.get_traced_memory()
out["scenario_single"] = {"peak_KiB_over_baseline": (peak - base) / 1024, "retained_KiB_after_return": (cur - base) / 1024}
tracemalloc.stop()

# 3. audit growth: 1000 runs through the same path (50 batches of 20), retained bytes per 1000 runs
srv.AUDIT.clear()
tracemalloc.start()
base = tracemalloc.get_traced_memory()[0]
for k in range(50):
    rows, _ = ds.run_batch("fair", 20, 100 + k)
    for x in rows:
        srv._record(x)
cur, peak = tracemalloc.get_traced_memory()
tracemalloc.stop()
n = len(srv.AUDIT)
out["audit_growth"] = {"runs": n, "retained_MB_total": (cur - base) / 2**20,
                       "retained_MB_per_1000_runs": 1000 * (cur - base) / 2**20 / n,
                       "jsonl_MB_per_1000_runs": 1000 * os.path.getsize(os.path.join(scratch, "audit.jsonl")) / 2**20 / n,
                       "peak_MB_during_loop": (peak - base) / 2**20}

# 4. process RSS of this interpreter after the loop
proc = psutil.Process()
out["process_rss_MB_after_1000_runs"] = proc.memory_info().rss / 2**20
out["note"] = "retained = tracemalloc current minus baseline; audit held in AUDIT list (no eviction)."
os.makedirs(os.path.join(HERE, "results"), exist_ok=True)
with open(os.path.join(HERE, "results", "memory.json"), "w") as fh:
    json.dump(out, fh, indent=1)
print(json.dumps(out, indent=1))
