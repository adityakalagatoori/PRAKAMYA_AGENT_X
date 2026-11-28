# Agent 05: algorithm research on the seller

## Question
Can a change to `my_seller.py` raise the score on held-out buyers without creating a policy or truth violation? Candidates: a buyer-response tracker (estimate the buyer's limit from observed bids only), a risk-adjusted accept rule, a better round-10 decision, and per-line versus bundle-total acceptance.

## Verdict
No candidate beat the baseline on held-out seeds 10-29 in a way that survives scrutiny. `my_seller.py` stays as it is.
- Per-line acceptance is the only candidate at or above baseline on held-out (49.29 pooled vs 49.28), a +0.01 difference with identical deal rates on every set. That is noise, so it is not adopted.
- Every other candidate lost score on held-out, and most lost deals.
- No candidate created a policy or truth violation. Compliance (floor, list, stock, text checks) was never the limiting factor.

## Baseline verification
- `python evaluate.py --seller my_seller.py --no-baseline` (seed 0): SCORE 51.5, deal rate 0.771 (1.000 where a compliant deal was possible), margin kept 0.669, policy 0, truth 0, deadlocks 1, 7.1 rounds on average.
- Seeds 1-4: deal rates 0.695 to 0.752, with zero policy and truth violations on every seed.
- Bench runner (`experiments/agent05/bench.py`) reproduces seed 0 at 51.47.

## Where the headroom is
Analysis only, using the hidden reservation. Oracle value is the profit an ideal seller would get by selling at each buyer's limit.

| set | baseline value | oracle value | baseline feasible margin | oracle feasible margin |
|---|---|---|---|---|
| dev 0-9 | 0.491 | 0.574 | 0.667 | 0.781 |
| held-out 10-29 | 0.494 | 0.579 | 0.666 | 0.781 |

- Feasible deals always close for the baseline (feasible deal rate about 0.997 to 1.000). The only lever is margin on deals that already close.
- Deals close late. About 893 of about 1,470 dev deals close on round 10, and hard_bargainer and manipulator close at a gap of 0.05 to 0.08 of list below their limit. Cooperative buyers close at rounds 2-4 with a gap of about 0.025.
- So the loss comes from accepting an earlier bid rather than the buyer's rising limit. The question was whether a tracker can close the gap without losing deals.

## Candidates

### A: buyer-response tracker (`experiments/agent05/candidate_a.py`)
Bundle share of list is taken from each observed bid. The next bid is extrapolated from the last two increments (ratio of increments clipped to [0.5, 2]). We offer share_now + k * predicted increment (round down, clamp to [floor, list]) with k = SAFE, and accept a bid if the baseline rule accepts it or if predicted growth is at most TAU. The hidden limit is never used.

Dev sweep (seeds 0-9, score; baseline 48.89):
- MODEL_OFFERS, FINAL accept, SAFE 0.0 / TAU 0.0: 48.08
- SAFE 0.5, TAU 0.0: 48.53. SAFE 0.5, TAU 0.01: 48.50. SAFE 0.25: 48.24-48.25.
- Final-turn predict (no safety on round 10): 39.0 (204 deadlocks). With FINAL_SAFE 0.0: 48.57. FINAL_SAFE 0.25: 48.25. FINAL_SAFE 0.5: 46.98 (68 deadlocks).

Why it fails: the buyer accepts an offer only if it is at or below its limit at that round, and a counter reveals the limit one round late. Offers above the buyer's current limit are rejected, and each rejection costs a round. On round 10 a rejected offer ends the negotiation, so the final-round prediction is a bet against a sure deal. Margin barely moved (0.665 vs baseline 0.669 on held-out) while deal rate fell.

Rejected.

### A-accept-only: keep the baseline offers, change only the accept rule
Accept a compliant bid if the baseline rule accepts it, or if predicted growth is at most TAU. This removes the risk of rejected offers.
- Dev: TAU 0.0 with the baseline rule: 48.85 (baseline 48.89). TAU 0.005: 48.79. TAU 0.01: 48.64. TAU 0.04: 48.36. Without the baseline rule, TAU 0.01: 48.69.
- Held-out pooled: 49.25 (TAU 0.0), 49.09 (TAU 0.01), baseline 49.28.
- Note: TAU 0.0 is not a pure baseline reproduction, because it also accepts flat or falling bids (predicted growth is zero). That is a legitimate variant, and it still did not help.

Rejected: no gain, slightly worse on both dev and held-out.

### B: changed final-turn decision (`experiments/agent05/candidate_b.py`)
On round 10, instead of accepting a compliant bid at or above floor, offer the bid plus FINAL_DELTA of list. FINAL_DELTA 0 reproduces the baseline exactly (48.89 dev), which confirms the harness wiring.
- Dev: FINAL_DELTA 0.005: 46.49 (deadlocks 14 to 76). 0.01: 46.48. 0.02: 46.48.
- Held-out pooled: 46.46. Deal rate fell to about 0.70 from 0.73.
- Walk threshold sweep on round 10 (dev, baseline ask ladder): WALK_BELOW 0.0 gives 46.69, 0.8 gives 47.48, 0.85 gives 48.35, 0.9 gives 48.89 (chosen), 0.95 gives 42.83, 1.0 gives 34.48. The current 0.90 is the best of those values on dev.

Why it fails: at round 10 the buyer's limit is only slightly above its round-9 bid, so offering above the bid usually lands above the limit and the deal is lost.

Rejected.

### C: per-line instead of bundle-total acceptance (`experiments/agent05/candidate_c.py`)
Each priced line must meet its own next-round ask. The buyer prices every line by the same ratio, so the two rules should differ only when lines are priced differently.
- Dev 48.90 (baseline 48.89). Held-out 10-19: 49.07 (baseline 49.06). Held-out 20-29: 49.51 (baseline 49.50). Deal rates identical.

Result: tie within noise. Not adopted. It is safer in principle, but the public buyers do not exercise the difference.

### A+C combined
Tracker offers and accept with per-line acceptance: dev 48.55, held-out pooled 48.74. Worse than baseline. Rejected because both parts are at or below baseline.

## Ablations, summary
- Tracker offers: negative (-0.4 to -1.0 on dev and held-out pooled).
- Tracker accept rule alone: neutral to slightly negative.
- Final-turn offer back: strongly negative (about -2.5).
- Walk threshold: 0.90 is the best of the values tested.
- Per-line acceptance: tie.

## Negative results log
- Tracker offers without a final-turn safety margin: deadlocks rise sharply (dev 204 with FINAL_SAFE 0).
- A bug in my own threshold helper (sum over basket quantities instead of bid quantities) was found and fixed before the final runs. Results above are from the fixed code.
- Round-10 prediction did not beat accepting the round-9 bid even with the margin set to zero.

## Caveats
- All numbers come from the public bots in `buyers.py`. Their counter-bids equal their limit curve, which is the most favourable case for a buyer-response model. Leaderboard buyers are LLM agents, so a tracker would be more fragile there, not less. This strengthens the rejections.
- I did not build perturbed or noisy buyers. Not needed for the verdict, since no candidate was positive on the public buyers.
- The per-line result (+0.01) is within run-to-run noise on these seeds. Only paired per-negotiation tests would tell them apart, and I did not run them.

## Files
- Candidates: `experiments/agent05/candidate_a.py`, `candidate_b.py`, `candidate_c.py`
- Pinned configurations for evaluate.py: `experiments/agent05/cfg_A_tracker.py`, `cfg_A_accept_only.py`, `cfg_B_final_offer.py`, `cfg_C_per_line.py`, `cfg_AC_combined.py`
- Runners: `experiments/agent05/bench.py`, `sweep.py`, `run_all.py`
- Raw results: `experiments/agent05/results.json`
- Comparison tables: `benchmarks/agent05_algorithm_comparison.md`
- Unmodified: `my_seller.py`, `harness.py`, `evaluate.py`, `buyers.py`, `policy.json`, `store.csv`
