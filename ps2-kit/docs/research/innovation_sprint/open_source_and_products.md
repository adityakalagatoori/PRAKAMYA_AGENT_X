# Open-source and product scan: seller-side, policy-bounded, evidence-producing agents

Scan date: 2026-11-21. Sources are GitHub repo pages, IETF drafts, PyPI and vendor docs, read through WebSearch and WebFetch. Dates are the ones shown on the page at the time of the scan. "Not shown" means the page did not expose a commit date, so the item is unverified on freshness. Items marked **unverified** rest on a secondary listing or a search snippet, not on the repo's code. No code was copied into the repo.

## 1. LLM negotiation agents (buyer-side and seller-side)

| Item | URL | Last activity seen | Licence | What it implements (from README/tree) | Side |
|---|---|---|---|---|---|
| AgenticPay (SafeRL-Lab) | https://github.com/SafeRL-Lab/AgenticPay | Not shown (110 commits) | MIT | `agenticpay/agents/` with `BaseAgent`, `BuyerAgent`, `SellerAgent`. Each agent holds a private bottom price: buyer `buyer_max_price`, seller `seller_min_price`. Deal acceptance is a `price_tolerance` threshold. Contract mode parses proposals in `step()`. Scoring classes `GlobalScore`, `BuyerScore`, `SellerScore`. Local serving via vLLM/SGLang. | Both (benchmark) |
| A2A-NT (ShenzheZhu) | https://github.com/ShenzheZhu/A2A-NT | Not shown (67 commits) | Not shown | Research runner (`main.py`, `Conversation.py`, `LanguageModel.py`, `MarkAnomaly.py`). Seller is given a wholesale cost. `MarkAnomaly.py` flags `out_of_wholesale` after runs. This is detection, not enforcement. Separate `--buyer-model` and `--seller-model`. | Both |
| negmas-llm (PyPI) | https://pypi.org/project/negmas-llm/ | Not verified (page failed to load) | Not verified | LLM negotiators for the negmas framework. Preferences are utility functions, so a floor can in principle be a utility threshold. Whether the floor is enforced in code was not confirmed. | Both |
| AgoraBench (ACL 2026) | https://github.com/ericoh929/Agorabench | Not verified | Not verified | Market-regime negotiation benchmark, scored on utility and deal rate. Not checked in detail. | Both |
| PrefBench | https://github.com/ChaosTheProducer/PrefBench | Not verified | Not verified | Hidden-preference pricing simulator for an LLM seller. Research only. | Seller |

## 2. Agent-to-agent commerce frameworks and samples

| Item | URL | Last activity seen | Licence | What it implements | Side |
|---|---|---|---|---|---|
| Agentic Commerce Protocol (ACP) | https://github.com/agentic-commerce-protocol/agentic-commerce-protocol | Spec version 2026-04-17; commit date not shown | Apache-2.0 | Spec-only repo: `spec/` (OpenAPI `openapi.agentic_checkout.yaml`), `rfcs/`, `examples/` (request/response samples), `changelog/`. No `samples/` directory and no runnable seller. Reference implementations are external. Inventory and signing are not specified in the repo page. Sellers may expose REST or MCP. | Seller-facing spec (merchant implements the checkout endpoint) |
| Google AP2 (Agent Payments Protocol) | https://github.com/google-agentic-commerce/AP2 | Commit date not shown (54 commits) | Apache-2.0 | `docs/` (spec and flows), `code/sdk/python/ap2/` (`models/`, `sdk/`, `tests/`), `code/samples/python/scenarios/` (human-present card flow at `a2a/human-present/cards/run.sh`), plus Go and Android scenarios. Samples mock payment providers. Mandate signing is described in secondary guides as verifiable credentials (Intent, Cart, Payment Mandates). **Unverified in code:** no file name in the SDK tree showed signing or verification, and the mandate-handling files were not opened. | Buyer-side agent with merchant-side counterpart |
| merchant-mcp (Autopay Lab) | Repo URL from a secondary listing: github.com/autopaylab/merchant-mcp (the URL I guessed returned 404) | Not verified | MIT per a Glama listing | Claimed tools: catalog lookup, checkout creation, transaction status. Backends via a `MerchantAdapter` interface. The listing does not settle which adapters ship (mock built in; Stripe and Visa TAP both mentioned). **Unverified.** | Seller-side (merchant gateway) |
| Stripe/OpenAI ACP sample wrappers | Found under topic pages, not fetched | Not verified | Not verified | Not checked. | Seller-side |

Procurement and MCP servers found in search: ReplenishRadar MCP (https://github.com/replenishradar/mcp; stockout and PO tools; 0 stars; third-party listing only), Crossmint procurement MCP (1 star, no licence), Spryker Commerce MCP (vendor product). None were opened in code.

## 3. Verifiable receipts, signed offers, audit logs

| Item | URL | Last activity seen | Licence | What it implements | Side |
|---|---|---|---|---|---|
| obsigna (agent-receipts org) | https://github.com/agent-receipts (repo `obsigna`) | Nov 16, 2026 | Apache-2.0 (per org listing) | Described as "cryptographically signed audit trails for AI agent actions." Protocol spec in `spec/` with JSON schemas; SDKs in Go, TypeScript, Python; an MCP proxy in the monorepo; `obsigna-daemon`. Signing algorithm and hash-chain design were **not** confirmed from code. | Either (receipt producer and verifier) |
| agent-receipts dashboard | https://github.com/agent-receipts/dashboard | Nov 16, 2026 | Apache-2.0 | "Local read-only web UI for browsing and verifying receipt databases." 2 stars, 2 open issues. | Verifier UI |
| attest (archived) | https://github.com/ojongerius/attest | Apr 2, 2026 (archived) | Apache-2.0 | Predecessor of the above. Superseded. | - |
| Acta Signed Receipts (IETF Internet-Draft) | https://datatracker.ietf.org/doc/draft-farley-acta-signed-receipts/ | Draft -01 Apr 2026, -03 Aug 2026 | Draft (IETF) | Signed JSON receipts for MCP tool-access decisions. Ed25519 signatures, RFC 8785 canonicalisation, optional previous-receipt hash for chaining. Offline verification. Not a finished standard. | Either |
| Agent Action Receipts (Sahu draft) | https://www.ietf.org/archive/id/draft-sahu-agent-action-receipts-00.html | Aug 2026 | Draft | Individually signed JSON action records, NDJSON logs, single signer per log. | Either |
| Vaara receipt (IETF draft) | https://datatracker.ietf.org/doc/html/draft-sirkkavaara-vaara-receipt-11 | Up to -12, Sep 2026 | Draft | Signed decision records, recomputable; ships conformance vectors and a standalone checker. | Either |

The three drafts overlap, and none binds a receipt to a pricing decision (floor check, margin check) or to a stock reservation. That is the gap relevant here.

## 4. Deterministic policy engines applied to LLM outputs

| Item | URL | Last activity seen | Licence | What it implements | Side |
|---|---|---|---|---|---|
| Guardrails AI | https://github.com/guardrails-ai/guardrails | Latest news item Jul 6, 2026; no release date shown | Apache-2.0 | `Guard().use(Validator, on_fail=...)`. Validators are pre-built risk checks, for example `RegexMatch` with `OnFailAction.EXCEPTION`. `Guard.for_pydantic` for structured output. Validator hub. The page says the remote hosted inference is being discontinued, with a planned cutoff of Aug 25, 2026 (already past as of this scan, so verify the current state). Reask and fix actions were not shown on the page. | Either (output validation) |
| NeMo Guardrails (NVIDIA) | https://github.com/NVIDIA-NeMo/Guardrails | Telemetry snapshot Aug 18, 2026; release v0.25.0 | Apache-2.0 | Rails for input, output, retrieval, tool call and tool result. Deterministic rules: regex and CEL expressions ("apply deterministic pattern and expression rules"). LLM-judged rails: moderation and fact-checking prompts. Colang dialog flows exist per the docs but were not confirmed on the page. | Either (generic) |

Neither library has a pricing concept (floor, margin, cost). Both would need a custom rail or validator that receives the offered price and the seller's floor. CEL rules in NeMo are the closest thing to a deterministic price-floor expression that is already present in an open-source tool.

## 5. Stock-aware checkout and inventory reservation for agents

| Item | URL | Last activity seen | Licence | What it implements | Side |
|---|---|---|---|---|---|
| Checkout.com Inventory API (beta) | https://www.checkout.com/docs/payments/accept-payments/accept-a-payment-via-agentic-commerce/manage-stock-for-agentic-commerce-checkout | Vendor docs; date not shown | Proprietary | Per-variant stock with short-lived holds taken by an agent during checkout. Holds are committed on sale, released on abandonment, expire automatically. Idempotency keys stop double reservation. Single stock pool per variant; no multi-location. | Seller-side |
| Mercora (secondary listing only) | Not verified | Not verified | Not verified | Described as reserve inventory, then price and tax, then authorise, then create order, with rollback on failure. **Unverified.** | Seller-side |
| Shopify Cart Reserve | https://apps.shopify.com/cart-reserve | Not shown | Paid app (from $39/month) | Cart-level holds that release on session expiry. Not agent-specific. | Seller-side |
| n8n order-allocation template | https://n8n.io/workflows/19550-orchestrate-multi-store-order-allocation-with-openai-postgres-and-slack/ | Not shown | Template | OpenAI agent reserves and releases stock per store. Closest DIY pattern found. Not a checkout system. | Seller-side |

No open-source, agent-facing stock hold with TTL and idempotency was found.

## Strongest existing item per area

1. **Negotiation (seller floor):** AgenticPay (MIT). It has an explicit seller reservation price, a deal-acceptance threshold, and scoring. It does not show a deterministic floor check outside the LLM, and its README does not describe policy or tool enforcement. A2A-NT only detects wholesale violations after the fact.
2. **Agent commerce:** ACP (Apache-2.0) for the checkout contract, and AP2 (Apache-2.0) for mandate-style authorisation. ACP has no runnable samples. AP2 samples mock the payment provider.
3. **Receipts and audit:** obsigna plus its dashboard (Apache-2.0, updated Nov 16, 2026). Signing scheme not confirmed from code.
4. **Policy engine:** NeMo Guardrails (Apache-2.0, v0.25.0). It has deterministic regex and CEL rules, plus tool-call rails. Guardrails AI is the simpler validator-style option.
5. **Stock-aware checkout:** Checkout.com Inventory API. It is proprietary and beta, but it is the only item with holds, release, expiry and idempotency.

## What existing items do not do (for a seller-side, policy-bounded, evidence-producing agent)

- **Negotiation:** None of the open-source negotiators enforces a seller floor or margin as a deterministic check on each offer before it leaves the agent. Floors are either prompted or only scored after the run. There is no per-offer decision record.
- **Commerce:** ACP and AP2 specify the message flow but not a seller-side pricing policy. Mandates limit what the buyer's agent may spend, not what the seller's agent may accept.
- **Receipts:** The receipt drafts and obsigna sign generic actions. None signs a price-floor evaluation (inputs, rule version, result) or ties it to a stock hold in one record.
- **Policy:** Guardrails AI and NeMo validate text or tool arguments. Neither knows about cost, margin, or inventory. Using CEL rules in NeMo for a floor check is possible but unproven here.
- **Stock:** The only real holds with TTL and idempotency are commercial. A local ledger with the same semantics is absent from open source.

## Three most useful gaps

1. **Deterministic offer gate with evidence.** Nothing open-source takes an LLM-proposed price and checks it against floor, margin and stock in code, then emits a signed decision record (inputs, rule version, outcome). This is the central missing piece for the project. obsigna's spec or the Acta draft's chain format could carry the record.
2. **Stock hold tied to the offer.** A seller agent that holds units with TTL and idempotency when it quotes, and releases them on expiry or rejection, has no open-source reference. The Checkout.com semantics are a usable spec to copy in design (not in code).
3. **Verifiable negotiation log for the buyer's side too.** The benchmarks (AgenticPay, A2A-NT) score outcomes but do not produce tamper-evident transcripts. A seller that logs every offer with a hash chain would make results auditable against buyer agents without trusting the operator.

## Open items I could not close

- Freshness (last commit) is not shown for AgenticPay, A2A-NT, AP2, ACP, and merchant-mcp. Check the repos' commit history before citing them as active.
- AP2 mandate signing and obsigna's signing algorithm are unconfirmed from code. Read `code/sdk/python/ap2/sdk/` and `obsigna/spec/` directly.
- negmas-llm and merchant-mcp pages did not load (negmas-llm PyPI page errored; merchant-mcp guessed URL returned 404). Their licence and feature claims are secondhand.
- The Guardrails AI "hosted inference discontinued" notice (cutoff Aug 25, 2026) needs confirming before relying on the library's runtime model.
