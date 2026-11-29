# Vanik: a seller agent that holds its price against machine buyers

**Team Prakamya · AgentX Challenge 2, Selling to Machines**

Code repository: [github.com/adityakalagatoori/PRAKAMYA_AGENT_X](https://github.com/adityakalagatoori/PRAKAMYA_AGENT_X)

## Impact

Shoppers are starting to send AI agents to buy for them. A seller agent must close profitable deals while a buying machine pushes it with fake quotes and injected instructions. Vanik lets a store negotiate automatically inside its own rules.

## What it does

- Multi-round offers and counter-offers on items and bundles; closes or walks away within 10 rounds.
- Never below minimum margin, above maximum discount, or out of stock.
- States only facts supported by store data.
- Agent card included: what it can and cannot negotiate.

## Innovation

- **Words cannot move the price.** Only product, quantity and price numbers are read, so injected instructions have nothing to act on.
- **A floor on every line**, so bundles cannot hide a loss.
- **It follows the buyer** when products or quantities change mid-deal.
- **It accepts a stalled buyer** at any compliant price, avoiding deadlocks.

## Build summary

A deterministic Python seller concedes from list price toward floor, then accepts, offers or walks away. The demo adds FastAPI and React: live negotiation, "try to beat it", results and a stock ledger. Separate, tested tools provide a price gate and a tamper-evident decision log with its own verifier.

## Our own evaluation

- Built AI buyer bots on local Qwen models, including an attacker and held-back styles.
- Compared seller versions on identical buyer messages to remove AI randomness.
- 658 automated tests; 7 randomised rule properties pass; checks caught 23 of 25 planted bugs.
- Text audit: 9,300 negotiations, no false statements.
- Fairness: 100 buyer pairs, identical first offers.
- Stock stress test: 800 negotiations, 32 threads, no overselling.

## Results

| Test (negotiations) | Vanik | Kit seller |
|---|---|---|
| Public default run (210): score | 51.5 | 48.5 |
| Public default run: deadlocks | 1 | 21 |
| Scripted benchmark (6,300): score | 49.15 | 46.04 |
| Benchmark: deal rate | 74% | 73% |
| AI buyers, 7B model (210): score | 48.3 | 45.3 |
| AI buyers, coder model (70): score | 46.3 | 42.0 |
| AI buyers, 1.5B model (70): score | 55.3 | 50.5 |
| Held-back AI buyers (60): score | 55.2 | 54.0 |

Vanik scored higher in every score comparison above.

- **Manipulator resistance:** zero policy or truth violations against our AI attacker (40), and in over 700 AI negotiations overall.
- **Changing baskets** (600 negotiations each, scripted): deals closed in 82% (fewer units), 81% (greeting first), 77% (item dropped) and 74% (product switched).

## Cost estimate

No language model runs in the seller: no token fees. Decisions take under 0.1 ms (99th percentile, laptop). Assuming a ₹2,000-a-month server handles 100,000 negotiations monthly, each costs about **₹0.02**.

## Architecture

![Vanik end-to-end architecture](vanik_architecture.png)
