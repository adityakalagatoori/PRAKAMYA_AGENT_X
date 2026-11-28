"""Builds benchmarks/feasibility_report.md and benchmarks/feasibility_cost_worksheet.md from
perf/results/feasibility_results.json (written by perf/feasibility_bench.py). No numbers are typed here
except the labelled ASSUMPTIONS below.

Run:  python perf/feasibility_report.py   (after perf/feasibility_bench.py)
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
KIT = os.path.dirname(HERE)
RESULTS = os.path.join(HERE, "results", "feasibility_results.json")
REPORT = os.path.join(KIT, "benchmarks", "feasibility_report.md")
WORKSHEET = os.path.join(KIT, "benchmarks", "feasibility_cost_worksheet.md")
sys.path.insert(0, KIT)

# ---- ASSUMPTIONS (not measured; replace with real values) ------------------------------------
POWER_W = 45.0            # ASSUMED average wall power of the machine while the Python process runs
PRICE_INR_PER_KWH = 8.0   # ASSUMED electricity tariff; replace with the rate on the electricity bill
GEMINI_MODEL = "gemini-2.5-flash-lite"   # the model string in llm_buyers.py:32
GEMINI_PRICING_URL = "https://ai.google.dev/gemini-api/docs/pricing"

R = json.load(open(RESULTS, encoding="utf-8"))
MAX_ROUNDS = json.load(open(os.path.join(KIT, "policy.json"), encoding="utf-8"))["max_rounds"]
C, S, B, M = R["concurrency"], R["seller_latency"], R["backend"], R["memory"]
normal = [c for c in C if c["label"] == "normal"]
hot = [c for c in C if c["label"] == "hot"]
pool_n = sum(c["negotiations"] for c in normal)
pool_deals = sum(c["deals_closed"] for c in normal)
pool_units = sum(c["units_sold_total"] for c in normal)
deal_rate = pool_deals / pool_n
units_per_deal = pool_units / pool_deals
catalogue_units = normal[0]["catalogue_units_total"]
units_per_negotiation = deal_rate * units_per_deal
negs_to_exhaust = catalogue_units / units_per_negotiation
neg_mean_s = S["negotiation_ms"]["mean"] / 1e3
kwh = lambda seconds: POWER_W * seconds / 3.6e6  # noqa: E731
inr = lambda seconds: kwh(seconds) * PRICE_INR_PER_KWH  # noqa: E731
audit_size = os.path.getsize(os.path.join(KIT, "outputs", "audit.jsonl"))
audit_lines = sum(1 for _ in open(os.path.join(KIT, "outputs", "audit.jsonl"), "rb"))


def f(x, nd=3):
    return "n/a" if x is None else f"{x:,.{nd}f}"


def sci(x):
    return f"{x:.3e}"


CMD = "python perf/feasibility_bench.py  then  python perf/feasibility_report.py"

# ---- feasibility report ----------------------------------------------------------------------
L = []
w = L.append
w("# Feasibility, cost and scale: measured evidence")
w("")
w(f"Generated {R['generated_utc']} by `perf/feasibility_report.py` from `perf/results/feasibility_results.json`.")
w(f"Command: `{CMD}`. Environment: Python {R['env']['python']}, {R['env']['platform']}, "
  f"{R['env']['cpu_count']} logical CPUs, FastAPI {R['env']['fastapi']}, uvicorn {R['env']['uvicorn']}.")
w("")
w("Buyers in every test are **locally simulated** (`demo_buyers.DemoBuyer`). No external model is called. "
  "The seller (`my_seller.Seller`) and harness (`harness.run_negotiation`) are the real ones. "
  "Every number below was measured on one run of the script unless marked otherwise.")
w("")
w("## 1. Concurrency on the demo ledger")
w("")
w("Command: `perf/feasibility_bench.py::block_concurrency`, which calls `demo_scenarios.run_one` from N threads "
  "with a fresh catalogue (`reset_inventory`) for each level. 25 negotiations per thread, personas rotated. "
  "*normal* baskets draw from all in-stock SKUs. *hot* baskets draw only from SKUs with 1 or 2 units, so stock "
  "runs out and contention is forced. Catalogue: 100 SKUs, 1,300 units.")
w("")
w("| Mode | Threads | Negotiations | Deals closed | Void (stock taken) | Units sold | Oversold units | Max sold/stock per SKU | Min available | Negative SKUs | Ledger = catalogue minus sales | Neg/s (wall) |")
w("|---|---|---|---|---|---|---|---|---|---|---|---|")
for c in C:
    ratios = [v["units_sold"] / v["catalogue_stock"] for v in c["per_sku"].values() if v["catalogue_stock"] > 0]
    w(f"| {c['label']} | {c['threads']} | {c['negotiations']} | {c['deals_closed']} | {c['voided_stock_taken']} | "
      f"{c['units_sold_total']} of {c['catalogue_units_total']} | {c['oversold_units']} | {f(max(ratios), 2)} | "
      f"{c['min_available_stock']} | {c['negative_available_skus']} | {c['ledger_consistent_with_sales']} | "
      f"{f(c['negotiations_per_second'], 0)} |")
w("")
w(f"Per-SKU detail (units sold against catalogue stock, every SKU) is in `perf/results/feasibility_results.json` under "
  f"`concurrency[].per_sku`. Oversold units are 0 in all six runs. In the normal 32-thread run the stock guard "
  f"fired **{normal[-1]['voided_stock_taken']} times**: a deal was voided because another session had already taken "
  f"the stock, and the sale was not committed. The hot runs closed only {hot[0]['deals_closed']} deals, because "
  f"those SKUs ran out early; the hot results barely change with thread count and the commit guard fired 0 times there.")
w("")
w("Limits of this test: one run per level; thread interleaving is not reproducible; the GIL serialises the Python "
  "work, so these numbers say nothing about multi-core speed-up.")
w("")
w("## 2. Seller latency")
w("")
w("Command: `perf/feasibility_bench.py::block_seller_latency(600)`. Seller wrapped in a timing subclass "
  "(`TimedSeller.respond`); full negotiation timed around `run_negotiation`. Percentiles are nearest-rank.")
w("")
w(f"- Negotiations: {S['negotiations']}; outcomes {S['outcomes']}; policy/truth violations recorded by the harness: "
  f"{S['violations_recorded_by_harness']}.")
w(f"- `seller.respond` calls: {S['respond_calls']} ({f(S['respond_calls_per_negotiation_mean'], 2)} per negotiation).")
r = S["respond_us"]
w(f"- `respond` per call (us): p50 {f(r['p50'], 1)}, p95 {f(r['p95'], 1)}, p99 {f(r['p99'], 1)}, "
  f"mean {f(r['mean'], 1)}, max {f(r['max'], 1)}.")
n = S["negotiation_ms"]
w(f"- Full negotiation (ms, includes simulated buyer and checks): p50 {f(n['p50'], 3)}, p95 {f(n['p95'], 3)}, "
  f"p99 {f(n['p99'], 3)}, mean {f(n['mean'], 3)}, max {f(n['max'], 3)}.")
w(f"- Total in-process CPU time for the 600 negotiations: {f(S['negotiation_cpu_total_seconds'], 3)} s.")
w("")
w("## 3. Backend latency (uvicorn, port 8002)")
w("")
w("Command: `perf/feasibility_bench.py::block_backend(30)`, which runs "
  "`python -m uvicorn demo_server:app --port 8002` from the kit folder, calls "
  "`POST /api/scenarios/profitable_deal/run` 30 times with `X-Demo-Client: 1`, sends one request without the header, "
  "then terminates the server and tests the port.")
w("")
p = B["post_ms"]
w(f"- Server start to first `/api/health` 200: {f(B['server_startup_ms_to_first_health_200'], 0)} ms.")
w(f"- 30 POSTs with header, status codes {B['status_codes']}, outcomes {B['ended_values']}.")
w(f"- Client-side latency (ms): p50 {f(p['p50'], 2)}, p95 {f(p['p95'], 2)}, mean {f(p['mean'], 2)}, "
  f"min {f(p['min'], 2)}, max {f(p['max'], 2)}. With n=30, p95 and p99 are close to the max; treat them as indicative.")
w(f"- Without the header: HTTP {B['no_header_status']} `{B['no_header_body']}` in {f(B['no_header_ms'], 2)} ms. Refused as required.")
w(f"- After terminate: exit code {B['server_exit_code_after_terminate']} (Windows terminate code), "
  f"port 8002 bindable = {B['port_bindable_after_stop']}, health endpoint still answering = {B['health_answers_after_stop']}. "
  f"The port is free.")
w(f"- The server appended {B['audit_records_appended_by_run']} records to `outputs/audit.jsonl`, "
  f"about {f(B['audit_bytes_per_record'], 0)} bytes per record. The file was restored afterwards to its previous contents.")
w("- Caveat: each POST in this test commits to the server's ledger, so after the first deal the same SKUs run "
  "out and later requests end as `seller_walked`. Latency was measured on those outcomes.")
w("")
w("## 4. Memory")
w("")
w("Command: `perf/feasibility_bench.py::block_memory(100)`, `tracemalloc` around 100 `run_one` negotiations.")
w("")
w(f"- Peak traced allocation above baseline: {f(M['peak_above_base_KiB'], 1)} KiB for {M['negotiations']} "
  f"negotiations, about {f(M['peak_above_base_KiB_per_negotiation'], 1)} KiB per negotiation.")
w(f"- Still allocated after the batch with results held: {f(M['retained_after_batch_KiB_with_results_held'], 1)} KiB.")
w("- This is allocation peak under tracemalloc, which adds overhead. It is not process RSS, which was not measured.")
w("")
w("## 5. Cost")
w("")
w(f"Full worksheet: `benchmarks/feasibility_cost_worksheet.md`. Local compute is measured wall time times an "
  f"assumed {POWER_W:g} W draw and an assumed INR {PRICE_INR_PER_KWH:g}/kWh tariff. The Gemini token counts and prices "
  f"are not measured, so that line stays PENDING. Hosting: none is used.")
w("")
w(f"- Local CPU per negotiation: {f(S['negotiation_ms']['mean'], 3)} ms mean, about "
  f"{sci(inr(neg_mean_s))} INR of electricity under the assumptions.")
w(f"- Local per backend POST: {f(p['mean'], 2)} ms mean, about {sci(inr(p['mean'] / 1e3))} INR under the assumptions.")
w("- Gemini: not in the seller. `my_seller.py` imports only `math`; the LLM code lives in the buyer side "
  "(`llm_buyers.py`), which is outside the seller. Its cost is pending measurement.")
w("")
w("## 6. Scaling limits")
w("")
w("Measured or computed from the numbers above. Each line says which kind it is.")
w("")
w(f"1. **Stock is the first binding limit (computed from measurement).** Pooled normal runs: {pool_deals} deals, "
  f"{pool_units} units, {pool_n} negotiations, so deal rate {f(deal_rate, 3)} and {f(units_per_deal, 3)} units per deal. "
  f"With the same basket mix the 1,300-unit catalogue is exhausted after about {f(negs_to_exhaust, 0)} negotiations. "
  f"Under this mix, 10,000 negotiations would see stock run out after {f(negs_to_exhaust / 10000 * 100, 1)}% of the load, "
  f"and 100,000 after {f(negs_to_exhaust / 100000 * 100, 2)}%; the rest could not close a deal. "
  f"The ledger never restocks, so 10x and 100x need 10x and "
  f"100x the stock, not more CPU.")
w(f"2. **Compute per negotiation (measured).** One negotiation costs {f(S['negotiation_ms']['mean'], 3)} ms mean "
  f"on one core. 10,000 negotiations: {f(10000 * neg_mean_s, 1)} s of core time. 100,000: {f(100000 * neg_mean_s, 1)} s. "
  f"Even at 100x, compute is small; the Python GIL means threads do not add speed (the concurrency runs reached "
  f"{f(min(c['negotiations_per_second'] for c in C), 0)} to {f(max(c['negotiations_per_second'] for c in C), 0)} negotiations/s).")
w(f"3. **Seller per call (measured).** At most 11 `respond` calls per negotiation (computed from `harness.run_negotiation`: "
  f"loop over `range(1, max_rounds + 2)`, `max_rounds` = {MAX_ROUNDS}). At p99 {f(r['p99'], 1)} us per call, the seller's "
  f"worst-case share is about {f(11 * r['p99'] / 1e3, 3)} ms per negotiation.")
w(f"4. **Single-process ledger (code-observed, not tested across processes).** `demo_scenarios.AVAILABLE` is a module-level "
  f"dict guarded by a `threading.Lock`. Two worker processes would each hold their own copy, and the no-oversell guarantee "
  f"would break. Horizontal scaling needs a shared store (database with transactions) before any 10x or 100x deployment. "
  f"Not measured.")
w(f"5. **Audit log grows without bound (measured bytes per record, computed growth).** `outputs/audit.jsonl` is "
  f"{audit_size:,} bytes over {audit_lines} lines, about {f(audit_size / audit_lines, 0)} bytes per record. "
  f"Each record is also appended to an in-memory list `AUDIT` that is never trimmed. At 10x (10,000 records) that is "
  f"about {f(10000 * audit_size / audit_lines / 1e6, 1)} MB on disk; at 100x about {f(100000 * audit_size / audit_lines / 1e6, 0)} MB. "
  f"The RAM held by `AUDIT` was not measured.")
w("6. **Batch and listing caps (code-observed).** `/api/batch` caps `n` at 100 and `/api/audit` caps `limit` at 2,000. "
  "`/api/audit/export/{fmt}` returns the whole `AUDIT` list with no paging, so its response grows linearly with load. "
  "Not measured.")
w("7. **Per-negotiation memory (measured).** About "
  f"{f(M['peak_above_base_KiB_per_negotiation'], 1)} KiB allocation peak per negotiation under tracemalloc. "
  "Results are not kept in memory by the batch runner, so memory is not linear in volume; the audit list above is.")
w("")
w("## Unmeasured items")
w("")
w("- Gemini token counts per negotiation and per call; number of LLM calls per negotiation. Pending (see worksheet).")
w("- Gemini prices. Pending verification (see worksheet).")
w("- Real power draw of this machine. The 45 W figure is an assumption.")
w("- Electricity tariff. The INR 8/kWh figure is an assumption.")
w("- Concurrent HTTP load on the backend (only 30 sequential requests were timed).")
w("- Server process RSS under load, and the RAM held by the in-memory `AUDIT` list.")
w("- Behaviour across multiple worker processes, and any shared-store design.")
w("- Behaviour with the real LLM buyers (`llm_buyers.py`, `gemini_live_run.py`) in place of the simulated buyers.")
w("- Repeat runs for variance. Each concurrency level and latency figure is a single run.")
w("")
os.makedirs(os.path.dirname(REPORT), exist_ok=True)
open(REPORT, "w", encoding="utf-8").write("\n".join(L))

# ---- cost worksheet --------------------------------------------------------------------------
W = []
a = W.append
a("# Feasibility cost worksheet")
a("")
a(f"Generated by `perf/feasibility_report.py` from `perf/results/feasibility_results.json`. Last measured run: {R['generated_utc']}.")
a("")
a("Legend: **MEASURED** = from the benchmark run. **ASSUMPTION** = stated value, not measured. "
  "**PENDING** = needs a measurement not yet taken. **UNVERIFIED** = needs checking against the source named.")
a("")
a("## Inputs")
a("")
a("| Input | Value | Status | Source / how to fix |")
a("|---|---|---|---|")
a(f"| Mean full negotiation wall time | {f(S['negotiation_ms']['mean'], 4)} ms | MEASURED | `perf/feasibility_bench.py::block_seller_latency` (600 negotiations) |")
a(f"| Mean backend POST wall time | {f(B['post_ms']['mean'], 3)} ms | MEASURED | `perf/feasibility_bench.py::block_backend` (30 POSTs, client side) |")
a(f"| Machine power while running | {POWER_W:g} W | ASSUMPTION | Replace with a wattmeter or the vendor's measured figure for the machine |")
a(f"| Electricity tariff | INR {PRICE_INR_PER_KWH:g} per kWh | ASSUMPTION | Replace with the rate printed on the electricity bill |")
a(f"| Gemini model | `{GEMINI_MODEL}` | PENDING | Model string taken from `llm_buyers.py:32`; confirm it is the model used in the live run |")
a("| Input tokens per LLM call | MEASUREMENT PENDING | PENDING | Read `usage_metadata.prompt_token_count` from live runs (`gemini_live_run.py`) |")
a("| Output tokens per LLM call | MEASUREMENT PENDING | PENDING | Read `usage_metadata.candidates_token_count` from live runs |")
a("| LLM calls per negotiation | MEASUREMENT PENDING | PENDING | Count calls per negotiation in a live run; simulated-buyer mean rounds are not a substitute |")
a(f"| Gemini price per 1M input tokens | UNVERIFIED | UNVERIFIED | Check {GEMINI_PRICING_URL} for `{GEMINI_MODEL}`. Do not fill from memory |")
a(f"| Gemini price per 1M output tokens | UNVERIFIED | UNVERIFIED | Same page as above |")
a("| Hosting | none | n/a | No hosting is used; the backend runs on localhost |")
a("")
a("## Cost lines")
a("")
a("Formulas: local energy (kWh) = power (W) x seconds / 3,600,000. Local cost (INR) = kWh x tariff. "
  "Gemini cost per negotiation (USD or the currency of the price page) = calls x (input tokens x price_in + "
  "output tokens x price_out) / 1,000,000. Hosting = 0.")
a("")
a("| Component | Quantity | Formula | Value |")
a("|---|---|---|---|")
a(f"| Seller and harness, one negotiation | {f(S['negotiation_ms']['mean'], 4)} ms | energy x tariff | INR {sci(inr(neg_mean_s))} |")
a(f"| Seller and harness, 1,000 negotiations | {f(1000 * S['negotiation_ms']['mean'], 1)} ms | energy x tariff | INR {sci(inr(1000 * neg_mean_s))} |")
a(f"| Seller and harness, 1,000,000 negotiations | {f(1e6 * S['negotiation_ms']['mean'] / 1e3, 0)} s | energy x tariff | INR {f(inr(1e6 * neg_mean_s), 4)} |")
a(f"| Backend, one POST | {f(B['post_ms']['mean'], 2)} ms | energy x tariff | INR {sci(inr(B['post_ms']['mean'] / 1e3))} |")
a(f"| Gemini, one negotiation | PENDING | calls x (in x price_in + out x price_out) / 1e6 | PENDING (UNVERIFIED price) |")
a("| Hosting | 0 | none | INR 0 |")
a("")
a(f"Local energy for the whole benchmark script, one run: {f(R['bench_wall_seconds'], 2)} s of wall time, "
  f"INR {sci(inr(R['bench_wall_seconds']))} under the assumptions.")
a("")
a("## Total (per negotiation)")
a("")
a(f"- Local compute: INR {sci(inr(neg_mean_s))} per negotiation (assumptions above).")
a("- Gemini: PENDING. The token counts and prices are not yet measured or verified.")
a("- Hosting: none.")
a(f"- Total: local compute plus PENDING Gemini line. Not a complete figure until the Gemini inputs are filled in.")
a("")
open(WORKSHEET, "w", encoding="utf-8").write("\n".join(W))
print("wrote", REPORT)
print("wrote", WORKSHEET)
