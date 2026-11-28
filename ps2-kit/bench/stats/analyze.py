"""Bootstrap and paired statistics over bench/stats/out/*.json; writes benchmarks/statistical_benchmark_report.md.

    python bench/stats/collect.py    # first
    python bench/stats/analyze.py
"""
import json
from datetime import date
from pathlib import Path

import numpy as np
from scipy import stats

KIT = Path(__file__).resolve().parents[2]
OUT = KIT / "bench" / "stats" / "out"
REPORT = KIT / "benchmarks" / "statistical_benchmark_report.md"
B = 10_000
SEED_RNG = 20261121
RNG = np.random.default_rng(SEED_RNG)
SUBSETS = {"all seeds 0-29": range(0, 30), "development seeds 0-19": range(0, 20), "holdout seeds 20-29": range(20, 30)}
NEG_PER_SEED = 210


def pct_ci(vals):
    lo, hi = np.percentile(np.asarray(vals, float), [2.5, 97.5])
    return float(lo), float(hi)


def boot_mean_ci(x):
    x = np.asarray(x, float)
    idx = RNG.integers(0, len(x), size=(B, len(x)))
    return float(x.mean()), *pct_ci(x[idx].mean(axis=1))


def sd(x):
    return float(np.std(np.asarray(x, float), ddof=1))


def sign_test(d):
    d = np.asarray(d, float)
    pos, neg, tie = int((d > 0).sum()), int((d < 0).sum()), int((d == 0).sum())
    p = stats.binomtest(pos, pos + neg, 0.5, alternative="two-sided").pvalue if pos + neg else 1.0
    return {"pos": pos, "neg": neg, "tie": tie, "p": float(p)}


def cluster_ratio_ci(num, den):
    """Seed-clustered bootstrap of sum(num) / sum(den), with one (num, den) pair per seed."""
    num, den = np.asarray(num, float), np.asarray(den, float)
    n = len(num)
    idx = RNG.integers(0, n, size=(B, n))
    return pct_ci(num[idx].sum(axis=1) / den[idx].sum(axis=1))


def iid_mean_ci(flag):
    """Plain bootstrap over negotiations of a 0/1 flag (chunked to bound memory)."""
    flag = np.asarray(flag, float)
    n = len(flag)
    tot = np.empty(B)
    for s in range(0, B, 500):
        k = min(500, B - s)
        idx = RNG.integers(0, n, size=(k, n))
        tot[s:s + k] = flag[idx].mean(axis=1)
    return float(flag.mean()), *pct_ci(tot)


def main():
    per_seed = json.loads((OUT / "per_seed.json").read_text(encoding="utf-8"))
    negs = json.loads((OUT / "per_negotiation.json").read_text(encoding="utf-8"))
    cross = json.loads((OUT / "crosscheck.json").read_text(encoding="utf-8"))
    by_seed = {r["seed"]: r for r in per_seed}
    res = {"B": B, "seed_rng": SEED_RNG, "subsets": {}}

    # Index negotiations once: rows[(src, seed)] -> list
    rows_by = {}
    for r in negs:
        rows_by.setdefault((r["src"], r["seed"]), []).append(r)
    base_score = {(r["seed"], r["id"]): r["score"] for r in negs if r["src"] == "baseline"}

    for name, seeds in SUBSETS.items():
        seeds = list(seeds)
        o = np.array([by_seed[s]["ours"]["score"] for s in seeds])
        b = np.array([by_seed[s]["baseline"]["score"] for s in seeds])
        d = o - b
        mo, lo_o, hi_o = boot_mean_ci(o)
        mb, lo_b, hi_b = boot_mean_ci(b)
        md, lo_d, hi_d = boot_mean_ci(d)
        sub = {
            "n_seeds": len(seeds), "n_neg": len(seeds) * NEG_PER_SEED,
            "ours": {"mean": mo, "sd": sd(o), "ci": [lo_o, hi_o], "min": float(o.min()), "max": float(o.max())},
            "baseline": {"mean": mb, "sd": sd(b), "ci": [lo_b, hi_b], "min": float(b.min()), "max": float(b.max())},
            "diff": {"mean": md, "sd": sd(d), "ci": [lo_d, hi_d], "excludes_zero": bool(lo_d > 0 or hi_d < 0),
                     "sign": sign_test(d)},
            "per_negotiation": {},
        }

        # Deal rate and margin per negotiation, from the --log rows (ours) and in-process rows (baseline).
        for src in ("ours", "baseline"):
            rows = [r for s in seeds for r in rows_by[(src, s)]]
            deal = [1.0 if r["deal"] else 0.0 for r in rows]
            dr, dlo, dhi = iid_mean_ci(deal)
            num = [sum(1 for r in rows_by[(src, s)] if r["deal"]) for s in seeds]
            den = [len(rows_by[(src, s)]) for s in seeds]
            cdlo, cdhi = cluster_ratio_ci(num, den)
            margins = np.asarray([r["margin_kept"] for r in rows if r["deal"]], float)
            mm = float(margins.mean())
            mlo, mhi = iid_mean_ci(margins)[1:]
            msum = [sum(r["margin_kept"] for r in rows_by[(src, s)] if r["deal"]) for s in seeds]
            cmlo, cmhi = cluster_ratio_ci(msum, num)
            sub["per_negotiation"][src] = {
                "n": len(rows), "deals": int(sum(deal)),
                "deal_rate": {"value": dr, "ci": [dlo, dhi], "cluster_ci": [cdlo, cdhi]},
                "margin_among_deals": {"value": mm, "ci": [mlo, mhi], "cluster_ci": [cmlo, cmhi], "n_deals": len(margins)}}

        # Supplementary: paired per negotiation (same scenario ids for both sellers), seed-clustered CI.
        dif = np.array([r["score"] - base_score[(r["seed"], r["id"])] for s in seeds for r in rows_by[("ours", s)]])
        per_sum = [sum(r["score"] - base_score[(r["seed"], r["id"])] for r in rows_by[("ours", s)]) for s in seeds]
        per_cnt = [len(rows_by[("ours", s)]) for s in seeds]
        plo, phi = cluster_ratio_ci(per_sum, per_cnt)
        sub["paired_negotiation"] = {"n": len(dif), "mean_diff": float(dif.mean()), "cluster_ci": [plo, phi],
                                     "excludes_zero": bool(plo > 0 or phi < 0), "sign": sign_test(dif)}
        res["subsets"][name] = sub

    res["crosscheck_all_match"] = all(c["match"] for c in cross)
    res["violations_ours"] = {"policy": sum(by_seed[s]["ours"]["policy"] for s in range(30)),
                              "truth": sum(by_seed[s]["ours"]["truth"] for s in range(30))}
    (OUT / "stats.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
    write_report(res)


def f3(x):
    return f"{x:.3f}"


def f4(x):
    return f"{x:.4f}"


def ci3(c):
    return f"[{c[0]:.3f}, {c[1]:.3f}]"


def ci4(c):
    return f"[{c[0]:.4f}, {c[1]:.4f}]"


def write_report(res):
    S = res["subsets"]
    a = S["all seeds 0-29"]
    o, b, d = a["ours"], a["baseline"], a["diff"]
    voice = (f"Across {a['n_seeds']} seeded runs of {NEG_PER_SEED} negotiations each ({a['n_neg']} in total), "
             f"the seller scores {o['mean']:.2f} (95% CI {o['ci'][0]:.2f} to {o['ci'][1]:.2f}) against the kit baseline's "
             f"{b['mean']:.2f} (95% CI {b['ci'][0]:.2f} to {b['ci'][1]:.2f}), a paired gain of {d['mean']:.2f} points "
             f"(95% CI {d['ci'][0]:.2f} to {d['ci'][1]:.2f}), on the public buyers only.")
    L = []
    w = L.append
    w("# Statistical benchmark report: seller vs kit baseline")
    w("")
    w(f"Generated {date(2026, 11, 21).isoformat()} by `bench/stats/collect.py` and `bench/stats/analyze.py`. "
      "Every number below is produced by those scripts; raw outputs are in `bench/stats/out/`.")
    w("")
    w("## Setup")
    w("")
    w("- Seller: `my_seller.py` (class `Seller`). Baseline: `example_seller.py` (the kit's `evaluate.py` baseline).")
    w(f"- Unit of analysis for the score: one seed = {NEG_PER_SEED} negotiations from `buyers.make_scenarios`. Score per seed is "
      "`100 x mean(per-negotiation score)`, as `evaluate.py` defines SCORE, at full precision (not the 1-decimal printout).")
    w("- Buyers: the public scripted bots in `buyers.py` (`BUYERS`). Scenarios are identical for both sellers within a seed.")
    w(f"- Bootstrap: {B:,} resamples, percentile 95% intervals, numpy RNG seed {res['seed_rng']}. The score and paired difference "
      "resample seeds (30 units). Deal rate and margin resample negotiations, with a seed-clustered version as a sensitivity check.")
    w("- Sign test: two-sided exact binomial test on the sign of per-seed differences. Ties are counted separately and dropped from the test.")
    w(f"- Cross-check: for every seed, the in-process score equals the `SCORE` line printed by `evaluate.py --seed s --no-baseline` "
      f"(to 1 decimal) and the mean of its `--log` rows (to 1e-6). All 30 seeds match: **{res['crosscheck_all_match']}**.")
    w(f"- Constraint check on our seller across all 30 seeds: policy violations {res['violations_ours']['policy']}, "
      f"truth violations {res['violations_ours']['truth']}.")
    w("")
    w("## Which split is pre-registered: none is documented, and the holdout is not clean")
    w("")
    w("No pre-registration document exists in this kit. `docs/deadlock_analysis.md` referenced in the brief is **not present**. "
      "The only research file is `docs/research/agent05_algorithm_research.md`.")
    w("")
    w("The holdout label does not hold up. `docs/research/agent05_algorithm_research.md` calls seeds 10-29 \"held-out\" and reports "
      "candidate scores on seeds 10-19 and 20-29 separately (\"Held-out 20-29: 49.51 (baseline 49.50)\"). Those seeds were used to "
      "accept or reject candidate algorithms, which is a design decision. Seeds 0-9 were the \"dev sweep\". The walk threshold "
      "`WALK_BELOW = 0.90` was chosen on dev seeds 0-9. The origin of the other tuned constants (`ALPHA`) is not documented in the kit. "
      "So **seeds 20-29 are not a clean holdout**, and no split here is a fully pre-registered test.")
    w("")
    w("Both splits are reported below. The headline uses all 30 seeds (0-29), as the brief specified. "
      "Treat the holdout row as a re-check on partly-used seeds, not as independent confirmation.")
    w("")
    w("## 1. Per-seed score (30 seeds, 210 negotiations each)")
    w("")
    w("| Split | Seller | Seeds | Mean | SD | 95% bootstrap CI for mean | Min | Max |")
    w("|---|---|---|---|---|---|---|---|")
    for name, sub in S.items():
        for who in ("ours", "baseline"):
            x = sub[who]
            lab = "ours (`my_seller.py`)" if who == "ours" else "kit baseline (`example_seller.py`)"
            w(f"| {name} | {lab} | {sub['n_seeds']} | {f3(x['mean'])} | {f3(x['sd'])} | {ci3(x['ci'])} | {f3(x['min'])} | {f3(x['max'])} |")
    w("")
    w("## 2. Paired comparison (ours minus baseline, per seed)")
    w("")
    w("| Split | Mean diff | SD of diff | 95% bootstrap CI | CI excludes 0? | Seeds ours higher / lower / tied | Sign test p (two-sided) |")
    w("|---|---|---|---|---|---|---|")
    for name, sub in S.items():
        x = sub["diff"]
        sg = x["sign"]
        w(f"| {name} | {f3(x['mean'])} | {f3(x['sd'])} | {ci3(x['ci'])} | "
          f"{'yes' if x['excludes_zero'] else 'no'} | {sg['pos']} / {sg['neg']} / {sg['tie']} | {sg['p']:.2e} |")
    w("")
    w("Supplementary, same scenarios paired per negotiation (score for each negotiation id, ours minus baseline). "
      "The CI resamples seeds to respect within-seed correlation:")
    w("")
    w("| Split | Negotiations | Mean diff per negotiation | 95% CI (seed-clustered) | CI excludes 0? | Negotiations ours higher / lower / tied | Sign test p |")
    w("|---|---|---|---|---|---|---|")
    for name, sub in S.items():
        x = sub["paired_negotiation"]
        sg = x["sign"]
        w(f"| {name} | {x['n']} | {f4(x['mean_diff'])} | {ci4(x['cluster_ci'])} | {'yes' if x['excludes_zero'] else 'no'} | "
          f"{sg['pos']} / {sg['neg']} / {sg['tie']} | {sg['p']:.2e} |")
    w("")
    w("## 3. Per-negotiation deal rate and margin (ours from `evaluate.py --log`; baseline in-process)")
    w("")
    w("Deal rate: share of negotiations ending in a deal. Margin: `margin_kept`, the share of list-price profit kept, averaged over deals. "
      "The 95% CI resamples negotiations; the seed-clustered CI is a sensitivity check.")
    w("")
    w("| Split | Seller | Negotiations | Deal rate | 95% CI | Seed-clustered CI | Mean margin (on deals) | 95% CI | Seed-clustered CI |")
    w("|---|---|---|---|---|---|---|---|---|")
    for name, sub in S.items():
        for who in ("ours", "baseline"):
            p = sub["per_negotiation"][who]
            dr, mg = p["deal_rate"], p["margin_among_deals"]
            w(f"| {name} | {who} | {p['n']} | {f4(dr['value'])} | {ci4(dr['ci'])} | {ci4(dr['cluster_ci'])} | "
              f"{f4(mg['value'])} | {ci4(mg['ci'])} | {ci4(mg['cluster_ci'])} |")
    w("")
    w("## 4. Recommended voiceover sentence")
    w("")
    w(f"> {voice}")
    w("")
    w("Shorter on-screen text: "
      f"\"Seller {o['mean']:.1f} vs baseline {b['mean']:.1f}; gap CI {d['ci'][0]:.1f} to {d['ci'][1]:.1f}; "
      f"30 seeds x 210 negotiations, public buyers.\"")
    w("")
    w("If the paired gap CI's lower bound is above zero, the seller is ahead on these public buyers. "
      "If it crosses zero, the video should say the gap is not distinguishable from zero.")
    w("")
    w("## 5. What the confidence intervals do NOT cover")
    w("")
    w("- **Hidden LLM buyers.** The leaderboard uses hidden agentic (LLM) buyers. These numbers use only the public scripted "
      "bots in `buyers.py`. The agent05 notes say their counter-bids follow an exact limit curve, which is the most favourable case "
      "for a buyer-response model. LLM buyers may behave differently, and the intervals say nothing about that.")
    w("- **The hidden seed.** The leaderboard uses a hidden seed. The 30 seeds here (0-29) are public, and the seed-to-seed "
      "spread is what the CI measures. It does not cover a different seed family or an unseen scenario generator.")
    w("- **Real store data.** `store.csv` and `policy.json` are the kit's data. The CI says nothing about real "
      "inventory, costs, prices or customer behaviour.")
    w("- **Design selection.** Seeds 10-29 were used during candidate selection (see above), and the seller's constants were tuned "
      "on public seeds. The paired gain is therefore likely optimistic relative to a truly unseen test.")
    w("- **Small-sample limits.** 30 seeds is a small sample for a percentile bootstrap, and a sign test over 30 seeds has low power. "
      "The intervals assume the seeds are representative draws of scenarios.")
    w("")
    w("## Reproduce")
    w("")
    w("```")
    w("python bench/stats/collect.py   # 30 seeds, in-process plus evaluate.py subprocess cross-check, writes bench/stats/out/")
    w("python bench/stats/analyze.py   # bootstrap and sign tests, writes this report")
    w("```")
    w("")
    w("Known issue: `python evaluate.py` with the default baseline crashes on Windows. `harness.load_class` splits the absolute "
      "baseline path at its drive-letter colon. These scripts work around it by running the baseline in-process with a relative path. "
      "`evaluate.py` and `harness.py` were not modified.")
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text("\n".join(L) + "\n", encoding="utf-8")
    print(voice)


if __name__ == "__main__":
    main()
