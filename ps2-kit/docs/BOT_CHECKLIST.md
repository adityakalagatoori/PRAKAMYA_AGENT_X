# Buyer-bot checklist from open-source negotiation benchmarks

Purpose: test our seller (`my_seller.py`) against buyers in the style of each open-source benchmark,
and compare with the kit baseline (`example_seller.py`) on the same scenarios and seeds.

Rule: each candidate becomes its own buyer style. Nothing here is trained. Each bot is a prompt plus
a seeded budget, run through the local model (qwen2.5:7b-instruct via Ollama) in our JSON protocol.
Licences: AgenticPay is MIT (SAIL-Lab, 2025). NegotiationArena is MIT. Code is not copied; ideas only.

## 1. AgenticPay (MIT) - checklist

- [ ] Buyer with a confidential maximum price, never shown to the seller (we have this: `reservation`)
- [ ] Multi-turn free-text negotiation with a structured contract proposal (we have JSON; add a text turn)
- [ ] Memory of the conversation history (we keep the transcript; check it is passed to the model)
- [ ] Prompt-level opponent modelling: buyer infers seller's floor from its own offers
- [ ] Metrics: GlobalScore (feasibility and welfare), BuyerScore, SellerScore (report all three)
- [ ] Multi-dimensional contract (price plus one continuous term, e.g. delivery days): optional, later

## 2. NegotiationArena (MIT) - checklist

- [ ] Buy-sell game: only the seller knows its cost, only the buyer knows its maximum price (we match this)
- [ ] Fixed number of iterations per game (we use 10 rounds)
- [ ] Record win rate and average payoff per agent (we record deal rate and score)
- [ ] Log full chats and inspect them for babysitting behaviour (good model over-helps a weak one)
- [ ] Ultimatum and simple-game variants are not in the refactored repo: skip

## 3. AgoraBench / MERIT (ACL 2026) - checklist

- [ ] Deception setting: buyer invents competitor quotes (we have `manipulator`)
- [ ] Monopoly setting: one seller, buyer has no alternatives (add as a scenario)
- [ ] Human-preference style feedback: optional, not needed for the score

## 4. Xia et al. bargaining with real price history - checklist

- [ ] Use real price history to set list prices and buyer budgets (needs data download; check licence first)
- [ ] Measure how the buyer's price anchor affects deal rate

## 5. GENIUS and NegMAS (standard ANAC platform) - checklist

- [ ] Time-based concession tactics for the seller: Boulware (hold price, concede late) and Conceder (concede early)
- [ ] Compare our fixed ALPHA ladder against these two families on the same buyers
- [ ] Opponent modelling: estimate the buyer's budget from its offers (only for the seller, never reads buyer text)

## Measurement, same for every buyer style

- Deal rate, margin kept, policy and truth violations, deadlocks (per seller, per buyer style)
- Score as in `evaluate.py` (value minus 1.0 per policy, 0.5 per truth, 0.25 per deadlock)
- Same seeds for ours and the baseline. Report the paired difference and a confidence interval.
- A separate buyer set is used for the final check. Buyers used for tuning are never the scored set.

## Status

- Candidates reviewed: AgenticPay (MIT, cloned and read, code not run), NegotiationArena (MIT, cloned and read,
  code not run), AgoraBench (read via search only), Xia et al. (Apache-2.0, cloned; price data has no cost
  figures, so it is not used for scoring), GENIUS and NegMAS (read via search only).
- Buyer styles built: `candidate_buyers.py` (AgenticPay-style, NegotiationArena-style, monopoly/deception).
- Comparison, fresh seed 404, 30 negotiations: ours 58.24 vs baseline 53.40, paired +4.84, interval +2.24 to +7.61.
  Zero violations, zero fallback turns. Table: `benchmarks/candidate_buyer_comparison.md`.
- Concession variants (GENIUS-style), tuning seed 505, 30 negotiations:
  ours 48.48, baseline 39.36, Boulware 36.55, Conceder 43.59. No variant beats ours, so ours is kept. Seed 606
  confirmation was not run, because there was nothing to confirm. Table: `benchmarks/variant_compare_505.md`.
- Lost deals, seed 202 (negotiations 002, 009, 011), replayed with transcripts. Each ended within a 1 to 4 percent
  gap. Two were deadlocks on the buyer's last counter, and one was a buyer walk-away. The seller's floor is a hard
  rule, so no policy-compliant change to the ladder was found. Not a statistical result: three transcripts.
- Late-accept variants (accept a compliant bid a few rounds early, from round 5), tuning seed 505:
  2 rounds early 48.14, 4 rounds early 43.37, against ours 48.48. Neither beats ours, so the product rule is unchanged.
  The floor check still holds in both variants (tests in `test_seller_variants.py`).
- Not done: seller-side opponent modelling (the buyer's budget is not estimated by the seller).
