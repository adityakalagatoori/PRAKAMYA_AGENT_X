# Architecture note: Vanik, Team Prakamya

## Components

| Part | File | Role |
|---|---|---|
| Seller | `ps2-kit/my_seller.py` | Rule-based, no language model. Makes every decision |
| Harness and scorer | `harness.py`, `evaluate.py` | Run turns; check offers against policy and claims against store data |
| Data | `store.csv`, `policy.json` | Price, cost, stock; minimum margin, maximum discount, 10 rounds |
| Demo | `demo_server.py`, `frontend/` | FastAPI and React console, with a locked stock ledger |
| Separate tools | `evidence/` | Price gate, hash-chained decision records, verifier. Not wired into the demo |
| Evaluation | `bench/`, `redteam/` | Benchmarks, AI buyers, attack, property and planted-bug checks |

## Message flow

Buyer JSON goes to the harness, then to the seller, which replies `offer`, `accept`, `walk_away` or a question.
The harness checks the reply and passes it to the buyer.

1. The basket follows the buyer. Unknown and zero-stock products are dropped; quantities are capped at stock. A
   counter may lower or drop lines, and adds units or products only at a compliant price.
2. Floor per line: `max(cost / (1 - min_margin), list x (1 - max_discount))`, rounded up.
3. Ask in round r: `floor + (list - floor) x ALPHA[r]`, with ALPHA falling from 1.00 to 0.00 over ten rounds.
4. Accept when every line is within basket and stock, priced between floor and list, and the total meets the next
   round's ask. From round 5, a buyer who has stopped raising its total is accepted at any compliant price.
5. On round 10, walk away if the bid is below 90 percent of floor. Otherwise offer this round's ask.

## Safeguards

- Buyer text is never read for decisions.
- Seller text states only prices, totals, out-of-stock items and quantity cuts, never cost or floor.
- The harness checks every message independently of the seller.

## Verification

658 automated tests. Public default run: 51.5 against 48.5 for the kit seller, 1 deadlock against 21, no policy or
truth violations. Scripted benchmark of 6,300 negotiations: 49.15 against 46.04.

## Limits

One process holds the stock ledger, so more processes need a shared database. One seller instance serves one live
negotiation at a time.

## Diagram

![Vanik end-to-end architecture](vanik_architecture.png)
