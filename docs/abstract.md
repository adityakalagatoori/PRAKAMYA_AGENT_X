# Vanik: a seller agent that holds its price against machine buyers

**Team Prakamya · AgentX Challenge 2, Selling to Machines**

**Try it live:** [vanik-prakamya.vercel.app](https://vanik-prakamya.vercel.app) · **Code:** [github.com/adityakalagatoori/PRAKAMYA_AGENT_X](https://github.com/adityakalagatoori/PRAKAMYA_AGENT_X)

## Impact

AI agents are starting to shop for people, and they never tire of haggling. Vanik lets any store negotiate with them automatically: closing profitable deals while never breaking its own rules.

## Innovation: a seller that cannot be sweet-talked

- **Injection-proof pricing by design.** Only product, quantity and price numbers are read. Fake quotes, fake managers and "ignore your rules" have nothing to act on.
- **A floor on every line**, so no bundle can hide a loss.
- **It follows the buyer** when products or quantities change mid-deal.
- **It rescues stalled deals** by accepting a compliant offer when the buyer stops moving.
- **Replayable:** same input, same answer, so every decision can be checked.
- **Honest by construction:** states only facts from store data.

## Build summary

A deterministic Python seller steps from list price toward floor over up to 10 rounds, then accepts, offers or walks away. A FastAPI and React console adds live negotiation, "try to beat it", results and a stock ledger. Separate, tested tools provide a price gate and a tamper-evident decision log. Agent card included.

## Tested hard

- AI buyer bots on local Qwen models, including an attacker and held-back styles.
- Versions compared on identical buyer messages, removing AI randomness.
- 658 automated tests; 7 randomised rule properties pass; checks caught 23 of 25 planted bugs.
- 9,300 negotiations audited: no false statements. 100 buyer pairs: identical first offers.
- 800 negotiations on 32 threads: nothing oversold.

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

- **Zero policy or truth violations** against our AI attacker (40), and in over 700 AI negotiations.
- **Changing baskets** (600 each, scripted): deals closed in 82% (fewer units), 81% (greeting first), 77% (item dropped), 74% (product switched).

## Feasibility, cost and scale

- **About ₹0.02 per negotiation**, estimated for a ₹2,000-a-month server handling 100,000 monthly.
- **No language model in the seller:** no token fees, no GPU.
- **Under 0.1 ms per decision** (99th percentile, laptop).
- **Prototype online today.**

**Implementation plan:**

- Load a store's catalogue and policy files.
- Connect buyer agents through one API around the seller's message handler.
- Move stock to a shared database, then run many copies side by side.

## Architecture

![Vanik end-to-end architecture](vanik_architecture.png)
