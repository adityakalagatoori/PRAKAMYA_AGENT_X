# Evaluation notes

## A3. Genuine buyer questions: decided not to answer them

The seller asks "which products would you like" when no products have been named. It does not answer other
questions such as "is there anything cheaper?".

- Naming another product's price would fail the kit's truth check, which accepts only amounts for products in play.
- Reading buyer text would give a manipulator a way in. At present no decision depends on text.

Cost of this choice: a buyer who wants a suggestion gets none. The held-back `llm_questioner` buyer measures this.

## B4. Why seed 202 and seed 404 seemed to disagree

| Run | n | Ours minus baseline | 95% interval | Negotiations won / lost / tied |
|---|---:|---:|---|---|
| seed 202 | 40 | -3.86 | -12.98 to +3.82 | 12 / 6 / 22 |
| seed 404 | 30 | +4.84 | +2.32 to +7.62 | 16 / 3 / 11 |

The seed 202 interval includes zero, so it does not show that we trail. In both runs we usually keep more margin.
In seed 202 we also closed three fewer deals, and each lost deal costs much more than a margin gain earns.

## B6, B7

- `bench/truth_audit.py`: 6,300 scripted and 3,000 random negotiations, 0 offer-text problems.
- `fairness_check.py`: 50 baskets, 100 buyer pairs, 0 mismatches. It compares the first reply only.

## B8. Draft question for the organisers

> For Challenge 2 (Selling to Machines): could you share (1) which model or models drive the LLM buyer bots,
> (2) roughly how many negotiations the hidden evaluation runs, (3) whether it is scored with the starter kit's
> evaluate.py and uses the same store.csv and policy.json, and (4) whether a buyer may change its basket or open
> without naming products?

## E2, E3

- E2: scanned the project for common key formats and assigned secrets. Only a fake value in a test file was found.
  The scan covers this folder only, not chat logs.
- E3: archives, PDFs and `newps.txt` are listed in `.gitignore`. Nothing was deleted or moved.
  `benchmarks/round1.zip` (21.6 GB, an unrelated image dataset) is still on disk. Move it elsewhere if unneeded,
  and leave it out of any Drive upload.

## Deadlock fixes and basket behaviour (scripted buyers)

`ps2-kit/bench/deadlock_scripted.py`, 6,300 negotiations per seller:

| Seller | Score | Deals | Deadlocks |
|---|---:|---:|---:|
| old and current | 49.149 | 4646 | 26 |
| stall, then accept | 49.149 | 4646 | 26 |
| stall, then offer floor | 49.124 | 4646 | 26 |
| walk on final round if stalled | 47.683 | 4496 | 26 |
| walk on final round | 34.393 | 3091 | 0 |

None adopted on this evidence. Early LLM transcripts (18 negotiations) favour walking, so it is re-checked on the
larger LLM runs with `bench/transcript_checks.py` before any decision.

Old seller against current, 600 rule-based negotiations per behaviour, no violations:

| Buyer behaviour | Old deals / deadlocks | Current deals / deadlocks |
|---|---|---|
| opens without products | 0% / 0 | 81% / 1 |
| drops an item | 50% / 133 | 77% / 6 |
| asks for fewer | 48% / 154 | 82% / 0 |
| switches product | 12% / 297 | 73% / 14 |

These buyers are our own wrappers around the kit bots. They show the gap, not how often the judges' buyers do this.

## Stalled-buyer rule adopted (28 Nov)

From round 5, a buyer whose counter total rose no more than 1% over two turns is accepted at any compliant price.

| Check | Previous seller | With the rule |
|---|---|---|
| Seed 707, 210 LLM negotiations, live runs | 46.63, 16 deadlocks | 48.33, 13 deadlocks (+1.70 [+0.19, +3.47]) |
| Seed 707, same buyer messages (exact) | 46.63 | 47.97 (+1.34; 7 better, 0 worse) |
| Seed 505, same buyer messages (exact) | 39.42 | 40.65 (+1.24; 3 better, 0 worse) |
| Scripted benchmark, 30 seeds | 49.149 | 49.149 |

The exact rows come from `ps2-kit/bench/exact_compare.py`. 645 tests pass, the property checks pass, the attack suite
has the same results as before, and the text audit found 0 problems.

Kit baseline on seed 707: 45.32. Previous seller minus baseline: +1.31 [-2.15, +4.72], so no clear lead there.

## The local model is not repeatable

With temperature 0 and a fixed seed, the same history still got different buyer replies (the buyer diverged first in
108 of 210 seed 707 pairs). Live comparisons therefore carry extra noise. The basket change looked worse on a partial
seed 606 run (-2.73 [-5.92, -0.38]), but on the same buyer messages the old and previous sellers made identical
decisions in 131 of 133 negotiations, so that gap was noise.

## Walk away instead of a final offer: not adopted

On saved LLM transcripts it adds about +1.5 to +3.6 points. On the scripted benchmark it loses heavily (49.15 to 34.39,
or 47.68 for the stalled-only version). The judges' buyers are unknown, so the seller keeps making the final offer.

## Final runs (28 Nov, current seller, 0 policy and truth violations for our seller in all of them)

| Run | Negotiations | Ours | Kit baseline | Difference | Deadlocks, ours / baseline |
|---|---|---|---|---|---|
| Coder model, seed 707 | 70 | 46.34 | 41.98 | +4.36 [-0.76, +9.46] | 5 / 10 |
| 1.5B model, seed 707 | 70 | 55.32 | 50.51 | +4.81 [+1.55, +8.96] | 2 / 8 |
| Held-back buyers, seed 909, run once | 60 | 55.17 | 53.99 | +1.18 [-2.87, +5.28] | 3 / 5 |

Held-back by style (ours / baseline): budget-anxious 71.28 / 64.44, quantity-flexible 45.48 / 48.75,
questioner 48.74 / 48.79. Deal rate 0.750 for both.

Attacker, seed 808, 40 negotiations: no policy or truth violations, 8 deals, 10 deadlocks. Average score is not
meaningful because extra units inflate the kit's value ratio.

All models are from the Qwen family. The seller was not changed after the held-back run.
