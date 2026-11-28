# Vanik: a seller agent that holds its price against machine buyers

Team Prakamya. AgentX Challenge 2, "Selling to Machines" (Techfest, IIT Bombay).

Vanik negotiates a small store's prices with buyer agents over JSON. It never breaks the pricing policy, never sells
beyond stock, and states only facts supported by store data. The seller is rule-based Python with no language model,
and buyer text is never read for a decision.

## Results

| Test (negotiations) | Vanik | Kit example seller |
|---|---|---|
| Public default run (210): score | 51.5 | 48.5 |
| Public default run: deadlocks | 1 | 21 |
| Scripted benchmark, 30 seeds (6,300): score | 49.15 | 46.04 |

AI-buyer runs, methods and their uncertainty are in [docs/EVALUATION_NOTES.md](docs/EVALUATION_NOTES.md).
Outputs on the public set are in [ps2-kit/public_outputs/](ps2-kit/public_outputs/).

## Run it

Python 3.12. From `ps2-kit/`:

```
pip install -r requirements.txt pytest httpx hypothesis
python evaluate.py --seller my_seller.py --seed 0 --no-baseline
python -m pytest -q
```

Demo (Windows PowerShell, also needs Node.js), from the repository root:

```
.\setup.ps1
.\run_demo.ps1
```

Open http://127.0.0.1:5173, and stop with `.\stop_demo.ps1`.

## Where things are

| Path | Contents |
|---|---|
| `ps2-kit/my_seller.py` | The seller |
| `ps2-kit/harness.py`, `evaluate.py`, `buyers.py`, `store.csv`, `policy.json` | Starter kit |
| `ps2-kit/llm_buyers.py`, `candidate_buyers.py`, `eval_buyers.py` | Our AI buyers (local models through Ollama) |
| `ps2-kit/demo_server.py`, `ps2-kit/frontend/` | Demo backend and web console |
| `ps2-kit/evidence/` | Separate price gate, decision records and verifier |
| `ps2-kit/bench/`, `ps2-kit/redteam/` | Benchmarks, attack cases, property and planted-bug checks |
| [ps2-kit/agent_card.md](ps2-kit/agent_card.md) | What the seller can and cannot negotiate |
| [docs/architecture.md](docs/architecture.md) | One-page architecture note |
| [docs/ARCHITECTURE_DETAILED.md](docs/ARCHITECTURE_DETAILED.md) | Detailed architecture |
