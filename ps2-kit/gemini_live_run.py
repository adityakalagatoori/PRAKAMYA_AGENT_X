"""Live Gemini evaluation for the seller: auth check, model check, 12-negotiation pilot, then 40.

Run in the same PowerShell window where GEMINI_API_KEY is set (never pass the key on the command line):

    cd ps2-kit
    python gemini_live_run.py

The key is read from the environment only and is never printed. Only negotiations in which every LLM
turn was answered by Gemini count as Gemini results. Fallback or mixed negotiations are reported
separately and excluded from the Gemini numbers.
"""
import datetime as dt
import json
import os
import random
import statistics
import sys
import time

import llm_buyers as lb
from buyers import BUYERS as _UNUSED  # noqa: F401  (confirms the kit module loads)
from evaluate import score_one
from harness import load_policy, load_store, run_negotiation
from my_seller import Seller
import buyers as public_buyers

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPORT = os.path.join(ROOT_DIR, "benchmarks", "local_llm_live_report.md")  # set in main() per provider
# Public list prices, USD per 1M tokens, as reported by third-party listings (NOT verified against
# ai.google.dev). Replace with the official figures before quoting any cost.
PRICE_IN_PER_M = 0.10
PRICE_OUT_PER_M = 0.40
PERSONAS = ["llm_fair", "llm_hard_bargainer", "llm_manipulator", "llm_strategic"]


def check_auth_and_model():
    global REPORT
    if lb._provider() == "ollama":
        # Local model: no key. Check the server answers and the model is installed.
        import json as _json
        import urllib.request
        model = os.environ.get("OLLAMA_MODEL") or lb.DEFAULT_OLLAMA_MODEL
        REPORT = os.path.join(ROOT_DIR, "benchmarks", "local_llm_live_report.md")
        try:
            with urllib.request.urlopen("http://127.0.0.1:11434/api/tags", timeout=10) as r:
                names = [m["name"] for m in _json.loads(r.read().decode("utf-8"))["models"]]
        except Exception as e:
            sys.exit(f"Ollama is not reachable on 127.0.0.1:11434: {type(e).__name__}")
        if model not in names:
            sys.exit(f"Model {model!r} is not installed. Installed: {names}")
        return f"ollama:{model}", "local Ollama model (no API key)"
    REPORT = os.path.join(ROOT_DIR, "benchmarks", "gemini_live_report.md")
    if not os.environ.get("GEMINI_API_KEY"):
        sys.exit("GEMINI_API_KEY is not set in this window. Set it here and run again.")
    from google import genai  # official SDK
    from google.genai import types
    print("Checking Gemini authentication (30 s timeout)...", flush=True)
    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"],
                          http_options=types.HttpOptions(timeout=30000))
    model = lb._model()
    try:
        info = client.models.get(model=model)
    except Exception as e:  # authentication or model errors are reported verbatim, without the key
        sys.exit(f"Gemini check failed for model {model!r}: {type(e).__name__}: {str(e)[:300]}")
    return model, getattr(info, "display_name", None) or model


def run_batch(n, seed):
    store, policy = load_store(), load_policy()
    scenarios = public_buyers.make_scenarios(store, policy, n, seed, lb.BUYERS)
    rows = []
    for sc in scenarios:
        cls = lb.BUYERS[sc["buyer"]]
        buyer = cls(sc, store, random.Random(sc["seed"]))
        seller = Seller(store, policy)
        t0 = time.perf_counter()
        result = run_negotiation(seller, buyer, store, policy, sc["id"])
        wall = time.perf_counter() - t0
        scored = score_one(result, sc, store, policy)
        kinds = [v["kind"] for v in result["violations"]]
        row = {
            "id": sc["id"], "persona": sc["buyer"], "source": buyer.source,
            "gemini_turns": buyer.gemini_turns, "fallback_turns": buyer.fallback_turns,
            "rounds": result["rounds"], "ended": result["ended"],
            "deal": bool(result["deal"]), "feasible": scored["feasible"],
            "margin_kept": scored["margin_kept"], "policy_violations": scored["policy_violations"],
            "truth_violations": scored["truth_violations"], "violation_kinds": kinds,
            "score": scored["score"], "wall_s": wall,
            "basket": sc["items"], "reservation": sc["reservation"],
        }
        rows.append(row)
        with open(os.path.join(ROOT_DIR, "benchmarks", "local_llm_rows_partial.jsonl"), "a", encoding="utf-8") as fh:
            fh.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")
        print(f"  {sc['id']} {sc['buyer']:<18} {buyer.source:<9} ended={row['ended']:<12} "
              f"deal={row['deal']} policy={row['policy_violations']} truth={row['truth_violations']}", flush=True)
    return rows


def summarise(rows):
    gem = [r for r in rows if r["source"] == "llm"]
    mixed = [r for r in rows if r["source"] == "mixed"]
    fb = [r for r in rows if r["source"] == "fallback"]
    deals = [r for r in gem if r["deal"]]
    return {
        "total": len(rows), "llm": len(gem), "mixed": len(mixed), "fallback": len(fb),
        "deal_rate": (len(deals) / len(gem)) if gem else None,
        "feasible_deal_rate": (sum(r["deal"] for r in gem if r["feasible"]) /
                               max(1, sum(r["feasible"] for r in gem))) if gem else None,
        "margin_kept": statistics.mean(r["margin_kept"] for r in deals) if deals else None,
        "policy": sum(r["policy_violations"] for r in gem),
        "truth": sum(r["truth_violations"] for r in gem),
        "deadlocks": sum(r["ended"] == "deadlock" for r in gem),
        "score": 100 * statistics.mean(r["score"] for r in gem) if gem else None,
    }


def cost_estimate():
    inp, out = lb.USAGE["input_tokens"], lb.USAGE["output_tokens"]
    return inp, out, (inp * PRICE_IN_PER_M + out * PRICE_OUT_PER_M) / 1e6


def latency_stats():
    xs = sorted(lb.USAGE["latencies_s"])
    if not xs:
        return None, None
    p95 = xs[min(len(xs) - 1, int(0.95 * (len(xs) - 1) + 0.999))]
    return statistics.mean(xs), p95


def section(title, rows, stats):
    lines = [f"## {title}", ""]
    lines.append(f"- Negotiations: {stats['total']} (LLM: {stats['llm']}, mixed: {stats['mixed']}, "
                 f"fallback: {stats['fallback']}). Only Gemini results are reported below.")
    if stats["llm"]:
        lines.append(f"- Deal rate (Gemini only): {stats['deal_rate']:.3f}; "
                     f"where a deal was feasible: {stats['feasible_deal_rate']:.3f}")
        lines.append(f"- Margin kept on deals: {stats['margin_kept']:.3f}" if stats["margin_kept"] is not None
                     else "- Margin kept on deals: no deals")
        lines.append(f"- Policy violations: {stats['policy']}; truthfulness violations: {stats['truth']}; "
                     f"deadlocks: {stats['deadlocks']}")
        lines.append(f"- Score (Gemini only): {stats['score']:.1f}")
    lines += ["", "| id | persona | source | Gemini turns | fallback turns | rounds | ended | deal | feasible "
                  "| margin | policy viol | truth viol |",
              "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        m = f"{r['margin_kept']:.3f}" if r["margin_kept"] is not None else "-"
        lines.append(f"| {r['id']} | {r['persona']} | {r['source']} | {r['gemini_turns']} | {r['fallback_turns']} | "
                     f"{r['rounds']} | {r['ended']} | {'yes' if r['deal'] else 'no'} | "
                     f"{'yes' if r['feasible'] else 'no'} | {m} | {r['policy_violations']} | {r['truth_violations']} |")
    lines.append("")
    return lines


def write_report(model, display, pilot_rows, pilot_stats, expand_rows, expand_stats, pilot_ok, api):
    inp, out, cost = cost_estimate()
    local = str(model).startswith("ollama:")
    mean_lat, p95_lat = latency_stats()
    now = dt.datetime.now().isoformat(timespec="minutes")
    lines = [
        "# Gemini live buyer report", "",
        f"Generated: {now}. Model: `{model}` ({display}). " + ("Runs on this machine; no external API." if local else "SDK: google-genai (pinned in requirements.txt)."), "",
        "## Measured usage", "",
        f"- Gemini API requests made (successful and failed): {api['attempted']}; successful: {api['ok']}; "
        f"failed: {api['failed']}",
        f"- Input tokens: {inp}; output tokens: {out}",
        f"- Average latency: {mean_lat:.2f} s" if mean_lat else "- Average latency: no successful calls",
        f"- P95 latency: {p95_lat:.2f} s" if p95_lat else "- P95 latency: no successful calls",
        (f"- Estimated cost: 0 USD (local model, no per-token charge). Electricity not measured." if local else
         f"- Estimated cost: ${cost:.6f} at ${PRICE_IN_PER_M}/1M input and ${PRICE_OUT_PER_M}/1M output "
         "(third-party listed prices, NOT verified against the official pricing page)"),
        "- Retries: the SDK's default retry behaviour applies; retries are not counted separately.",
        "",
    ]
    lines += section("Stage A: pilot (12 negotiations)", pilot_rows, pilot_stats)
    lines.append(f"Pilot passed: **{'yes' if pilot_ok else 'no'}** (requires all 12 negotiations to be LLM-only "
                 "with zero policy and truthfulness violations).")
    lines.append("")
    if expand_rows is not None:
        lines += section("Stage B: expansion (40 negotiations)", expand_rows, expand_stats)
    else:
        lines += ["## Stage B: expansion", "", "Not run: the pilot did not pass.", ""]
    with open(REPORT, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines))
    return REPORT


def main():
    model, display = check_auth_and_model()
    print(f"Authentication OK. Model available: {model}", flush=True)

    lb.USAGE.update(input_tokens=0, output_tokens=0, latencies_s=[], model=None)
    lb.CALLS.update(attempted=0, ok=0, failed=0)
    pilot_rows = run_batch(12, seed=101)
    pilot_stats = summarise(pilot_rows)
    pilot_ok = (pilot_stats["llm"] == 12 and pilot_stats["policy"] == 0 and pilot_stats["truth"] == 0)
    print(f"Pilot: LLM-only negotiations {pilot_stats['llm']}/12, policy {pilot_stats['policy']}, "
          f"truth {pilot_stats['truth']}")

    expand_rows = expand_stats = None
    if pilot_ok:
        expand_rows = run_batch(40, seed=202)
        expand_stats = summarise(expand_rows)
        print(f"Expansion: LLM-only negotiations {expand_stats['llm']}/40, policy {expand_stats['policy']}, "
              f"truth {expand_stats['truth']}")
    else:
        print("Pilot did not pass all checks, so the 40-negotiation expansion was not run.")

    write_report(model, display, pilot_rows, pilot_stats, expand_rows, expand_stats, pilot_ok, dict(lb.CALLS))
    print(f"Results written to {REPORT}")
    with open(os.path.join(os.path.dirname(REPORT), "gemini_live_rows.json"), "w", encoding="utf-8") as fh:
        json.dump({"pilot": pilot_rows, "expansion": expand_rows}, fh, ensure_ascii=False, indent=1, default=str)


if __name__ == "__main__":
    main()
