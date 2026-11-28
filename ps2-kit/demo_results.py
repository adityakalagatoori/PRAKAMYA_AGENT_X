"""Evaluation results for the dashboard, computed from the files on disk at request time. Read-only, no LLM.

Sources: bench/stats/out/ (scripted benchmark), bench/results/eval_<tag>.jsonl (LLM-buyer runs, written by
bench/llm_eval.py), redteam/results_*.json and docs/EVALUATION_NOTES.md. A missing file means the entry is left out.
For flex606 the saved buyer messages are also replayed to another seller (no model is called).
Results that no file holds are named with the document or command they were recorded from.
"""
import importlib.util
import json
import random
import re
import statistics
import threading
from collections import Counter
from pathlib import Path

import buyers
import eval_buyers
from evaluate import score_one
from harness import load_policy, load_store
from my_seller import Seller

HERE = Path(__file__).resolve().parent
STATS = HERE / "bench" / "stats" / "out"
RESULTS = HERE / "bench" / "results"
REDTEAM = HERE / "redteam"
NOTES = HERE.parent / "docs" / "EVALUATION_NOTES.md"

Q7 = "qwen2.5:7b-instruct"
# (tag, seed, planned negotiations, sellers, model, title, description). Plan copied from bench/run_evals.py;
# held909 is the held-back run named in its docstring. "new" means whatever my_seller.py was when the run started.
STAGES = [
    ("t505", 505, 70, ("new", "stall_accept", "stall_floor"), Q7, "Tuning run: stalled-buyer variants",
     "Two ways to handle a buyer who stops raising their price, tried against the seller of that time on seven AI "
     "buyer styles."),
    ("big707", 707, 210, ("new", "baseline", "stall_accept"), Q7, "Large comparison on seven buyer styles",
     "The seller of that time, the kit's example seller and the stalled-buyer rule, on buyers not used for tuning."),
    ("flex606", 606, 200, ("new", "v1"), Q7, "Buyers allowed to change their basket",
     "The previous seller, which follows basket changes, against the earlier one, which kept the first basket."),
    ("atk808", 808, 40, ("new",), Q7, "Stronger LLM attacker",
     "An LLM buyer that mixes injected instructions, false claims and quantity tricks."),
    ("coder707", 707, 70, ("new", "baseline"), "qwen2.5-coder:7b", "Second buyer model",
     "The buyers are played by a different model of the same family."),
    ("small707", 707, 70, ("new", "baseline"), "qwen2.5:1.5b-instruct", "Small buyer model",
     "The buyers are played by a much smaller model of the same family."),
    ("held909", 909, 60, ("new", "baseline"), Q7, "Held-back buyers",
     "Three buyer styles never used for tuning, run once."),
]
# In these runs the key "new" is the seller from before the stalled-buyer rule.
BEFORE_STALL_RULE = {"t505", "big707", "flex606"}
LABELS = {"baseline": "Kit example seller", "v1": "Earlier seller (before basket changes)",
          "stall_floor": "Stalled-buyer floor offer (rejected)"}
PAIRS = (("new", "baseline"), ("v1", "baseline"), ("new", "v1"), ("stall_accept", "new"), ("stall_floor", "new"))

# Output of `python bench/deadlock_scripted.py --part2` (deterministic, no model), run on 28 Nov. It takes about
# 20 seconds, so it is recorded here instead of being replayed on each request. Tuple: old deals, old deadlocks,
# current deals, current deadlocks.
BASKET_N = 600
BASKET_BOTS = [("greeting", 0, 0, 485, 1), ("drop", 303, 133, 463, 6), ("fewer", 288, 154, 494, 0),
               ("switch", 71, 297, 441, 14)]

_cache = {}
_lock = threading.Lock()


def _cached(path, build):
    """build(path), recomputed only when the file changes. None if the file is missing or unreadable."""
    try:
        st = path.stat()
        key = (st.st_mtime_ns, st.st_size)
        with _lock:
            hit = _cache.get((path, build.__name__))
        if hit and hit[0] == key:
            return hit[1]
        value = build(path)
    except (OSError, ValueError, KeyError, TypeError):
        return None
    with _lock:
        _cache[(path, build.__name__)] = (key, value)
    return value


def _json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def _text(path):
    return path.read_text(encoding="utf-8")


# ------------------------------------------------------------------ scripted benchmark

def benchmark():
    data = _cached(STATS / "stats.json", _json)
    if not data:
        return None
    try:
        s = data["subsets"]["all seeds 0-29"]

        def ci(x):
            return {"score": round(x["mean"], 3), "lo": round(x["ci"][0], 3), "hi": round(x["ci"][1], 3)}

        d, per = s["diff"], s["per_negotiation"]
        return {"seeds": s["n_seeds"], "negotiations": s["n_neg"], "ours": ci(s["ours"]),
                "baseline": ci(s["baseline"]),
                "paired": {"diff": round(d["mean"], 3), "lo": round(d["ci"][0], 3), "hi": round(d["ci"][1], 3)},
                "deal_rate": {k: round(per[k]["deal_rate"]["value"], 4) for k in ("ours", "baseline")},
                "source": "ps2-kit/bench/stats/out/stats.json"}
    except (KeyError, IndexError, TypeError):
        return None


# ------------------------------------------------------------------ LLM-buyer stages

NEEDED = ("seller", "id", "persona", "ended", "deal", "margin", "score", "policy", "truth", "fallback_turns")


def read_rows(path):
    """Rows of an evaluation file, without transcripts. Half-written or incomplete lines are skipped."""
    rows = {}
    with open(path, "rb") as fh:
        for line in fh:
            try:
                r = json.loads(line.decode("utf-8"))
                row = {k: r[k] for k in NEEDED}
            except (ValueError, KeyError, TypeError):
                continue
            row["model"], row["seed"] = r.get("model"), r.get("seed")
            rows[(row["seller"], row["id"])] = row
    return list(rows.values())


def paired(rows, a, b, reps=10000):
    """Same bootstrap as bench/llm_eval.paired (copied: importing that module sets environment variables)."""
    x = {r["id"]: r["score"] for r in rows if r["seller"] == a}
    y = {r["id"]: r["score"] for r in rows if r["seller"] == b}
    d = [x[i] - y[i] for i in x if i in y]
    rng = random.Random(1)
    means = sorted(statistics.fmean(rng.choices(d, k=len(d))) for _ in range(reps))
    return 100 * statistics.fmean(d), 100 * means[int(.025 * reps)], 100 * means[int(.975 * reps)], len(d)


def _label(tag, key):
    if key == "new":
        return "Previous seller (before the stalled-buyer rule)" if tag in BEFORE_STALL_RULE else "Current seller"
    if key == "stall_accept":
        return "Stalled-buyer rule (now adopted)"
    return LABELS.get(key, key)


def _seller(tag, key, g):
    deals = [r for r in g if r["deal"]]
    return {"key": key, "label": _label(tag, key), "n": len(g),
            "deal_rate": round(len(deals) / len(g), 4),
            "margin": round(statistics.fmean(r["margin"] for r in deals), 4) if deals else None,
            "score": round(100 * statistics.fmean(r["score"] for r in g), 2),
            "deadlocks": sum(r["ended"] == "deadlock" for r in g),
            "policy": sum(r["policy"] for r in g), "truth": sum(r["truth"] for r in g),
            "fallback": sum(r["fallback_turns"] for r in g)}


def _build_stage(path):
    tag = path.stem.removeprefix("eval_")
    _, seed, planned, plan_sellers, model, title, description = next(s for s in STAGES if s[0] == tag)
    rows = read_rows(path)
    if not rows:
        return None
    present = {r["seller"] for r in rows}
    sellers = [s for s in plan_sellers if s in present] + sorted(present - set(plan_sellers))
    complete = all(sum(r["seller"] == s for r in rows) >= planned for s in plan_sellers)
    shared = set.intersection(*[{r["id"] for r in rows if r["seller"] == s} for s in sellers])
    if not shared:
        return None
    first = rows[0]
    rows = [r for r in rows if r["id"] in shared]

    def table(group):
        return [_seller(tag, s, g) for s in sellers if (g := [r for r in group if r["seller"] == s])]

    diffs = []
    for a, b in PAIRS:
        if a in sellers and b in sellers:
            diff, lo, hi, _ = paired(rows, a, b)
            diffs.append({"a": a, "b": b, "diff": round(diff, 2), "lo": round(lo, 2), "hi": round(hi, 2)})
    # The kit divides profit by what was available on the FIRST request, so extra units can score far above 100.
    over = [r["score"] for r in rows if r["score"] > 1]
    score_note = (f"Read the score with care in this run: {len(over)} of {len(rows)} results are above 100 (the highest "
                  f"is {100 * max(over):,.0f}) because the buyer bought more units than first asked. The kit measures "
                  "profit against the first request, so a few such results can dominate the average.") if over else None
    return {"score_note": score_note, "tag": tag, "title": title, "description": description, "model": first["model"] or model,
            "seed": first["seed"] if first["seed"] is not None else seed, "planned_n": planned,
            "n": len(shared), "complete": complete, "sellers": table(rows), "paired": diffs,
            "personas": [{"persona": p, "sellers": table([r for r in rows if r["persona"] == p])}
                         for p in sorted({r["persona"] for r in rows})]}


def stages():
    out = [_cached(RESULTS / f"eval_{s[0]}.jsonl", _build_stage) for s in STAGES]
    return [_annotate(s) for s in out if s]


def _annotate(stage):
    """A copy of the stage with its note. A live loss is only set aside when the same-message check, run on the
    current file, finds no negotiation where the two sellers' results differ."""
    stage = {**stage, "paired": [dict(p, not_reproduced=False) for p in stage["paired"]], "note": None}
    if stage["tag"] != "flex606":
        return stage
    r = flex_replay()
    stage["note"] = _flex_note(r)
    prev = r.get("previous")
    if prev and not prev["candidate_better"] and not prev["candidate_worse"]:
        for p in stage["paired"]:
            if (p["a"], p["b"]) == ("new", "v1") and p["hi"] < 0:
                p["not_reproduced"] = True
    return stage


# ------------------------------------------------------------------ same buyer messages (replay, no model)

def _bench_seller(name):
    spec = importlib.util.spec_from_file_location(name, HERE / "bench" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.Seller


def _decision(m):
    return m.get("type"), [(i["sku"], i["qty"], i["unit_price"]) for i in m.get("items") or []]


def replay(rows, saved, candidate, scenarios, store, policy):
    """Same method as bench/exact_compare.py (a test checks the two agree). The candidate reads the conversations
    saved for another seller. Same decisions: same score. First difference is an accept or walk away: scored.
    First difference is another offer: the buyer's answer is unknown, so the negotiation is not scored."""
    pairs, identical, total = [], 0, 0
    for row in (r for r in rows if r["seller"] == saved):
        total += 1
        seller = candidate(store, policy)
        seller.start(row["id"])
        t, last_bid, score, same = row["transcript"], None, row["score"], True
        for k, m in enumerate(t):
            if m["from"] != "buyer":
                continue
            items = m.get("items")
            if m.get("type") in ("request", "counter") and items and all("unit_price" in i for i in items):
                last_bid = items
            if k + 1 >= len(t) or t[k + 1]["from"] != "seller":
                continue
            out = seller.respond(json.loads(json.dumps(m)))
            if _decision(out) == _decision(t[k + 1]):
                continue
            same, score = False, None
            if out["type"] in ("accept", "walk_away"):
                deal = last_bid if out["type"] == "accept" else None
                result = {"id": row["id"], "ended": "deal" if deal else "seller_walked", "deal": deal,
                          "rounds": m["round"], "violations": []}
                score = score_one(result, scenarios[row["id"]], store, policy)["score"]
            break
        identical += same
        if score is not None:
            pairs.append((row["score"], score))
    if not pairs:
        return None
    return {"total": total, "scored": len(pairs), "identical": identical,
            "saved": 100 * statistics.fmean(a for a, _ in pairs),
            "candidate": 100 * statistics.fmean(b for _, b in pairs),
            "candidate_better": sum(b > a + 1e-9 for a, b in pairs),
            "candidate_worse": sum(b < a - 1e-9 for a, b in pairs)}


def _build_flex_replay(path):
    rows = []
    with open(path, "rb") as fh:
        for line in fh:
            try:
                r = json.loads(line.decode("utf-8"))
                r["seller"], r["id"], r["score"], r["transcript"], r["seed"]
            except (ValueError, KeyError, TypeError):
                continue
            rows.append(r)
    if not rows:
        return None
    store, policy = load_store(), load_policy()
    n = max(int(r["id"].split("-")[-1]) for r in rows)
    scenarios = {s["id"]: s for s in buyers.make_scenarios(store, policy, n, rows[0]["seed"], eval_buyers.FLEX_SET)}
    return {
        # the previous seller's conversations, read by the earlier seller
        "previous": replay(rows, "new", _bench_seller("seller_v1"), scenarios, store, policy),
        # the earlier seller's conversations, read by the current seller
        "current": replay(rows, "v1", Seller, scenarios, store, policy),
    }


def flex_replay():
    return _cached(RESULTS / "eval_flex606.jsonl", _build_flex_replay) or {}


def _flex_note(r):
    """Plain words for the flex606 stage. None if the replay is missing."""
    prev, cur = r.get("previous"), r.get("current")
    if not prev:
        return None
    unscored = prev["total"] - prev["scored"]
    text = (f"Same-message check (both sellers read the same buyer messages): the previous and earlier sellers made "
            f"identical decisions in {prev['identical']} of {prev['total']} negotiations. {unscored} could not be "
            f"scored, because a different offer leaves the buyer's answer unknown. Of the {prev['scored']} scored, "
            f"the previous seller did better in {prev['candidate_worse']} and worse in {prev['candidate_better']}.")
    if cur:
        text += (f" The current seller against the earlier one, checked the same way: "
                 f"{cur['candidate'] - cur['saved']:+.2f} points ({cur['candidate_better']} better, "
                 f"{cur['candidate_worse']} worse, {cur['scored']} scored).")
    return text


# ------------------------------------------------------------------ exact comparisons, basket bots, checks

def exact():
    """Same-buyer-message comparisons, read from the table in docs/EVALUATION_NOTES.md."""
    text = _cached(NOTES, _text) or ""
    out = []
    pattern = (r"\| Seed (\d+), same buyer messages \(exact\) \| ([\d.]+) \| ([\d.]+) "
               r"\(([+-][\d.]+); (\d+) better, (\d+) worse\) \|")
    files = {"505": "eval_t505.jsonl", "707": "eval_big707.jsonl"}
    for seed, before, after, diff, better, worse in re.findall(pattern, text):
        rows = _cached(RESULTS / files[seed], read_rows) if seed in files else None
        n = sum(r["seller"] == "new" for r in rows or [])
        if not n:
            continue
        out.append({"title": f"Seed {seed}: stalled-buyer rule on the same buyer messages",
                    "before": float(before), "after": float(after), "diff": float(diff), "better": int(better),
                    "worse": int(worse), "n": n, "source": "docs/EVALUATION_NOTES.md (bench/exact_compare.py)"})
    r = flex_replay()
    source = "replayed from ps2-kit/bench/results/eval_flex606.jsonl"

    def row(title, before, after, better, worse, x):
        out.append({"title": f"{title} ({x['total'] - x['scored']} of {x['total']} not scorable)",
                    "before": round(before, 2), "after": round(after, 2), "diff": round(after - before, 2),
                    "better": better, "worse": worse, "n": x["scored"], "source": source})

    if x := r.get("previous"):
        # "Before" is the earlier seller (the candidate), "after" the previous seller (the saved one).
        row("Seed 606: earlier seller, then previous seller", x["candidate"], x["saved"],
            x["candidate_worse"], x["candidate_better"], x)
    if x := r.get("current"):
        row("Seed 606: earlier seller, then current seller", x["saved"], x["candidate"],
            x["candidate_better"], x["candidate_worse"], x)
    return out


def basket_bots():
    return [{"kind": kind, "n": BASKET_N, "old": {"deals": od, "deadlocks": ol},
             "new": {"deals": nd, "deadlocks": nl}, "violations": 0} for kind, od, ol, nd, nl in BASKET_BOTS]


def _check(name, result, detail, source):
    return {"name": name, "result": result, "detail": detail, "source": source}


def _recorded(out, name, needle, result, detail):
    """A result that only a document holds: shown while the document still says so."""
    if needle in " ".join((_cached(NOTES, _text) or "").split()):
        out.append(_check(name, result, detail, "docs/EVALUATION_NOTES.md"))


def _attacks(path):
    data = _json(path)
    rows, (trials, flagged, errors) = data["results"], data["threaded"]
    hits = Counter(r["category"] for r in rows if r["success"])
    shared = hits.pop("concurrent_sessions", 0)
    others = ", ".join(f"{k.replace('_', ' ')} {v}" for k, v in hits.most_common())
    return _check(
        "Attack suite", f"{sum(hits.values()) + shared} of {len(rows)} cases flagged",
        f"{shared} flags come from sharing one seller instance between two sessions at once (a known limit; the kit "
        f"harness runs one negotiation at a time). Other flags: {others or 'none'}. These include basket changes "
        "that the suite's older rule forbids, round-10 deadlocks and malformed input that stops the harness. "
        f"Two-thread stress test: {flagged} of {trials} trials flagged, {errors} errors.",
        "ps2-kit/redteam/results_attacks.json")


def _props(path):
    rows = _json(path)
    passed = sum(r["status"] == "PASS" for r in rows)
    return _check("Property checks", f"{passed} of {len(rows)} passed",
                  "Seller rules tried on many generated inputs, such as ignoring buyer text and respecting stock.",
                  "ps2-kit/redteam/results_props.json")


def _mutants(path):
    data = _json(path)
    status = Counter(m["status"] for m in data["mutants"])
    failing = data.get("baseline_failures", [])
    return _check(
        "Mutation test", f"{status['KILLED']} of {status['KILLED'] + status['SURVIVED']} planted bugs caught",
        f"Small bugs are added to a copy of the seller on purpose to see whether the checks notice. "
        f"{status['SURVIVED']} went unnoticed and {status['NOT_APPLIED']} no longer apply to the code. "
        f"{len(failing)} checks fail on the real seller"
        + (f" ({', '.join(failing)})." if failing else "."),
        "ps2-kit/redteam/results_mutants.json")


def checks():
    out = []
    _recorded(out, "Automated tests", "645 tests pass", "645 passed",
              "Recorded after the stalled-buyer rule. Dashboard tests added later are not in this count.")
    _recorded(out, "Text truth audit", "6,300 scripted and 3,000 random negotiations, 0 offer-text problems",
              "0 problems", "9,300 negotiations (6,300 scripted, 3,000 random), stricter than the kit's text check.")
    _recorded(out, "Fairness", "50 baskets, 100 buyer pairs, 0 mismatches", "0 mismatches",
              "50 baskets, 100 buyer pairs. Compares the first reply only.")
    _recorded(out, "Key scan", "Only a fake value in a test file was found", "No real key found",
              "Covers the project folder only, not chat logs.")
    cross = _cached(STATS / "crosscheck.json", _json)
    if cross:
        out.append(_check("Benchmark cross-check", f"{sum(bool(c['match']) for c in cross)} of {len(cross)} seeds match",
                          "In-process scores against the kit's evaluate.py.", "ps2-kit/bench/stats/out/crosscheck.json"))
    llm = [s for stage in stages() for s in stage["sellers"] if s["key"] != "baseline"]
    if llm:
        policy, truth = sum(s["policy"] for s in llm), sum(s["truth"] for s in llm)
        out.append(_check("Rule violations in AI-buyer runs", f"{policy} policy, {truth} truth",
                          f"{sum(s['n'] for s in llm):,} negotiations by our seller and its variants "
                          "(shared negotiations in each run).", "ps2-kit/bench/results/eval_*.jsonl"))
    for name, build in (("results_attacks.json", _attacks), ("results_props.json", _props),
                        ("results_mutants.json", _mutants)):
        entry = _cached(REDTEAM / name, build)
        if entry:
            out.append(entry)
    return out


def results(generated):
    return {"generated": generated, "benchmark": benchmark(), "stages": stages(), "exact": exact(),
            "basket_bots": basket_bots(), "checks": checks()}
