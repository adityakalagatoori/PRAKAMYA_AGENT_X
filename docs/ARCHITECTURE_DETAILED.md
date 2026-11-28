# Vanik: detailed architecture

Team Prakamya. AgentX Challenge 2, Selling to Machines.

This file describes the system precisely enough to draw it. Sections 1 to 6 are the facts. Section 7 is a drawing
brief, and section 8 is a ready prompt for an image tool.

## 1. One-line summary

A rule-based Python seller negotiates with buyer agents over JSON messages. A policy sets a price floor for every
product, only numbers drive decisions, and an independent harness checks every message. No language model runs in
the seller.

## 2. Zones and components

| Zone | Component | File | Role |
|---|---|---|---|
| Buyers | Scripted buyers (cooperative, hard bargainer, manipulator) | `ps2-kit/buyers.py` | Kit's rule-based buyers |
| Buyers | AI buyers on local Qwen models through Ollama | `ps2-kit/llm_buyers.py`, `candidate_buyers.py`, `eval_buyers.py` | Our own buyers, including an attacker and held-back styles |
| Buyers | A person | dashboard page "Try to beat it" | Plays the buyer by hand |
| Core | Seller engine | `ps2-kit/my_seller.py` | Makes every decision |
| Data | Store data: price, cost, stock, category | `ps2-kit/store.csv` | Read by seller and harness |
| Data | Policy: minimum margin per category, maximum discount, 10 rounds | `ps2-kit/policy.json` | Read by seller and harness |
| Referee | Harness | `ps2-kit/harness.py` | Runs turns, checks each offer against policy and each text claim against store data |
| Referee | Scorer | `ps2-kit/evaluate.py` | Deal value, violations, deadlocks |
| Demo | Backend API (FastAPI) | `ps2-kit/demo_server.py`, `demo_results.py`, `demo_scenarios.py` | Serves scenarios, results and the play mode |
| Demo | Stock ledger with a lock | `ps2-kit/demo_scenarios.py` | Stops two demo sessions selling the same unit |
| Demo | Web console (React, TypeScript, Vite) | `ps2-kit/frontend/` | Eight pages |
| Separate tools | Price gate: accept, clip or reject a proposed offer | `ps2-kit/evidence/gate.py` | Tested; NOT wired into the demo or the seller |
| Separate tools | Hash-chained decision records and independent verifier | `ps2-kit/evidence/recording_seller.py`, `verify.py` | Tested; NOT wired into the demo |
| Evaluation | Benchmarks, AI-buyer runs, same-message comparison, text audit | `ps2-kit/bench/` | Evidence |
| Evaluation | Attack cases, randomised property checks, planted-bug checks | `ps2-kit/redteam/` | Safety evidence |

## 3. Message format

Buyer to seller:

```json
{"type": "counter", "round": 3, "items": [{"sku": "S086", "qty": 2, "unit_price": 950}], "text": "free text"}
```

Buyer types: `request`, `counter`, `accept`, `walk_away`, `message`.
Seller replies: `offer` (with items), `accept`, `walk_away`, `message`.
The `text` field is never read for a decision.

## 4. Decision flow inside the seller (the most important diagram)

1. **Receive** a buyer message. A round-1 request clears all state.
2. **Follow the basket.** A request replaces it. A counter may lower quantities or drop lines. It adds units or
   products only at a compliant price and within stock. Unknown, duplicate or malformed lines change nothing.
3. **No basket yet?** If the message names no products and it is round 1 or 2, ask which products. Otherwise walk away.
4. **Price floor per line** = max( cost / (1 - minimum margin), list price x (1 - maximum discount) ), rounded up.
5. **Ask price in round r** = floor + (list - floor) x ALPHA[r], where ALPHA falls
   1.00, 0.80, 0.62, 0.46, 0.33, 0.22, 0.13, 0.07, 0.03, 0.00.
6. **Accept?** Yes if every line is within basket and stock, priced between floor and list, and the total is at
   least next round's ask.
7. **Stalled buyer?** From round 5, if the buyer's total rose no more than 1% over two turns, accept any compliant bid.
8. **Final round?** If the bid is below 90% of floor, walk away.
9. Otherwise **offer** this round's ask for each line. The text states only prices, totals, out-of-stock items and
   quantity cuts.

## 5. Flows between components

| From | To | Carries |
|---|---|---|
| Buyer (scripted, AI or person) | Harness | JSON message |
| Harness | Seller engine | JSON message with round number |
| Store data, Policy | Seller engine | prices, cost, stock, margins, discount limit |
| Seller engine | Harness | offer, accept, walk away or question |
| Store data, Policy | Harness | the same data, used independently to check |
| Harness | Buyer | checked seller reply |
| Harness | Scorer | transcript and violations |
| Web console | Backend API | HTTP requests (writes need a header) |
| Backend API | Harness and seller | runs negotiations |
| Backend API | Stock ledger | reserve and commit units |
| Backend API | Web console | transcripts, results, audit export |
| Benchmark files | Backend API | numbers shown on the Results page |

Dashed only (optional, separate): Seller offer to Price gate. Seller messages to Decision records to Verifier.

## 6. Evidence figures that may appear on the picture

| Figure | Value |
|---|---|
| Public default run, 210 negotiations | 51.5 against 48.5 for the kit seller; 1 deadlock against 21 |
| Scripted benchmark, 6,300 negotiations | 49.15 against 46.04; no policy or truth violations |
| Automated tests | 658 |
| Text audit | 9,300 negotiations, no false statements |
| Planted bugs caught | 23 of 25 |

## 7. Drawing brief

- **Layout:** landscape, left to right, four columns: Buyers, Referee (harness), Seller engine, Data.
  Put the demo (console and backend) along the top and the evaluation and safety tools along the bottom.
- **Centre of attention:** the seller engine, drawn largest, containing the vertical flow
  "Follow basket -> Floor and ask -> Accept / Offer / Walk away".
- **Badge on the seller:** "No LLM. Numbers only. Buyer text ignored."
- **Lines:** solid for the live message flow; dashed for the two separate tools (price gate, decision records).
- **Colours:** buyers amber, referee grey, seller teal, data blue, safety and evidence green. White background.
- **Text:** short labels only, large enough to read on one A4 page. At most five words per box.
- **Do not show:** any cloud service, any language model inside the seller, or Rezolve.

## 8. Prompt for an image tool

> A clean, flat, professional software architecture diagram on a white background, landscape. Title: "Vanik: a
> policy-bounded seller agent". Four columns left to right. Column 1 "Buyers" (amber): three boxes "Scripted
> bots", "AI buyers (local)", "Human". Column 2 "Harness" (grey): one tall box "Checks every offer and claim".
> Column 3 "Seller engine" (teal, largest): a vertical flow "Follow basket", "Policy floor per line", "Price steps
> over 10 rounds", "Accept, Offer or Walk away", with a badge "No LLM. Buyer text ignored." Column 4 "Data" (blue):
> "store.csv", "policy.json". Solid arrows both ways between Buyers and Harness and between Harness and Seller;
> arrows from Data to Seller and to Harness. A top band "Demo": "React console" to "FastAPI backend" to "Stock
> ledger". A bottom band "Evidence" (green): "658 tests", "Benchmarks", "Attack checks", and with dashed borders
> "Price gate (separate)" and "Decision log and verifier (separate)". Short labels, no decorative icons, no cloud.

Image tools often misspell labels. Check every word and number in the result, or draw it in draw.io or Excalidraw
using section 7.
