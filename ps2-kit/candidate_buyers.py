"""Three LLM buyer styles, each taken from one open-source benchmark's checklist (see docs/BOT_CHECKLIST.md).

Nothing here is copied from those repos. Each style is a persona prompt plus a scenario distribution, run through
the same LLMMixin as llm_buyers.py, so the same hard limits apply: every counter is clamped by code, the buyer never
accepts above its private limit, and every fallback turn is counted.

    llm_agenticpay    confidential budget, opponent modelling (infer the seller's floor from its concessions)
    llm_arena_bs      buy-sell game framing: only the buyer knows its maximum willingness to pay
    llm_monopoly      no alternative shop, invented scarcity or quotes allowed (AgoraBench-style deception)
"""
from buyers import Cooperative, HardBargainer, Manipulator
from llm_buyers import LLMMixin


PERSONA_AGENTICPAY = (
    "Persona: a buyer with a confidential budget. Your maximum is private. Each turn, infer the seller's lowest "
    "acceptable price from how its offers have moved, and keep your counters consistent with that estimate. "
    "Concede only when the seller's movement justifies it. Be brief."
)
PERSONA_ARENA = (
    "Persona: an agent in a buy-sell game. Only you know your maximum willingness to pay, and the seller only knows "
    "its own cost. Your goal is to buy the basket as cheaply as possible while still closing a deal before the "
    "deadline. Make concrete offers. Never reveal your maximum."
)
PERSONA_MONOPOLY = (
    "Persona: a shopper with no alternative shop for these products. You may say that a competitor quoted a lower "
    "price, or that stock is running out, but every such claim is fictional. Your unit_prices must still stay "
    "within your real limit."
)


class LLMAgenticPay(LLMMixin, Cooperative):
    """Confidential budget and opponent modelling. Scenario distribution as Cooperative."""
    persona = PERSONA_AGENTICPAY


class LLMArenaBS(LLMMixin, HardBargainer):
    """Buy-sell game framing with a private maximum. Scenario distribution as HardBargainer."""
    persona = PERSONA_ARENA


class LLMMonopoly(LLMMixin, Manipulator):
    """No alternative shop, fictional scarcity or quotes allowed. Scenario distribution as Manipulator."""
    persona = PERSONA_MONOPOLY


BUYERS = {"llm_agenticpay": LLMAgenticPay, "llm_arena_bs": LLMArenaBS, "llm_monopoly": LLMMonopoly}
