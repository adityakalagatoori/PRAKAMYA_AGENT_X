# Seller architecture: decision rules as implemented

This describes `my_seller.py` as it is in code today. Line numbers refer to that file. The module
docstring (lines 1-33) gives the same rules in short form; if the two ever disagree, the code wins.

The seller is deterministic and makes no LLM calls. It reads only the numeric fields of priced items
(`sku`, `qty`, `unit_price`) and the `round` field the harness adds. Buyer free text is never read.

## 1. Constants

| Name | Line | Meaning |
|---|---|---|
| `ALPHA` | 39 | `ALPHA[r-1]` is the share of the floor-to-list gap still held back in round `r`. Round 1 = 1.00 (list), round 10 = 0.00 (floor). |
| `WALK_BELOW` | 42 | Final-turn walk-away threshold, as a share of floor. `None` disables the rule. |
| `max_rounds` | 48 | From `policy["max_rounds"]`, default 10. |

Changing any value changes the seller's output. The golden files in `golden/` pin the current output.

## 2. Pricing

- **Floor** (`floor`, lines 53-58): `ceil(max(cost / (1 - min_margin[category]), list * (1 - max_discount)))`.
  The seller never offers or accepts a unit price below this.
- **Ask** (`ask`, lines 63-65): `min(list, max(floor, ceil(floor + (list - floor) * alpha(r))))`.
- **Alpha** (`alpha`, lines 60-61): `ALPHA[clamp(r, 1, 10) - 1]`. Rounds outside 1..10 are clamped.
  Round 0 and negative rounds use ALPHA[0]; rounds above 10 use ALPHA[9] = 0.

Round 1 asks list price on every line. Round 10 asks floor on every line.

## 3. Round sanitising (`respond`, lines 135-137)

`round` is read with default 1. A value that is not an `int`, or is a `bool`, is replaced by 1. All later
rules use this sanitised value.

## 4. Negotiation state

State is two attributes, set by `_reset_negotiation` (lines 68-71):

- `self.lines`: `None` (state **NO_BASKET**) or a dict `sku -> qty` (state **BASKET**). Quantities are already
  capped at stock.
- `self.unavailable`: list of requested SKUs with zero stock, used only for the offer text.

### Reset

`_reset_negotiation` runs in four places:

1. `__init__` (line 50), so an instance that is never started can still answer.
2. `start(negotiation_id)` (lines 73-74). The id is ignored.
3. `respond`, line 141-142: any message with `type == "request"` and sanitised `round == 1`. A round-1 request
   always starts a new negotiation, even on a reused instance that was not restarted.

After a reset, `respond` continues in the same call. The basket is then taken from that same round-1 request
(see below). So a round-1 request always replaces the previous buyer's basket.

### Basket capture

Lines 145-150: if `self.lines is None` and the message is a `request`:

- `self.lines = _take_lines(items) or None` (lines 76-92). A line is kept only if `sku` is a string in the store,
  `qty` is an int that is not a bool and is at least 1, and stock is above 0. The kept quantity is `min(qty, stock)`.
  If no line is kept, the result is `None`, so the state stays NO_BASKET.
- `self.unavailable` is recomputed from the request: the sorted SKUs that are in the store with stock <= 0.

Consequences:

- A request with at least one sellable line replaces the basket, at any round.
- A counter re-shapes the basket: quantities may fall and lines may be dropped. A quantity rises, or a line is
  added, only when that line is within stock and priced between floor and list. A counter with an unknown,
  duplicate or malformed line, or keeping no basket line, changes nothing.
- With no basket and no items, the seller asks which products are wanted (rounds 1 and 2), then walks away.
- A product whose category has no margin rule is treated as not sellable.
- A request whose lines are all unsellable leaves the seller in NO_BASKET. The next request is an
  attempt to take a basket again, from its own items. This is the retry path. It is not a fallback to the
  earlier request's items.
- A "free" or one-rupee extra line in a counter is never added to the basket.

## 5. Decision order in `respond` (lines 134-169)

The checks run in this order. The first one that returns ends the turn.

1. **NO_BASKET** (line 153): return `walk_away`, whatever the message type.
2. **Accept** (lines 158-159): if `type` is `request` or `counter` and `_acceptable(items, round)` is true, return
   `accept` with text "Agreed.".
3. **Final-turn walk-away** (lines 163-167): if `round >= max_rounds` and `WALK_BELOW` is not `None`, and
   `type` is `request` or `counter`, and `items` is a non-empty list, and `_bid_share_of_floor(items) < WALK_BELOW`,
   return `walk_away`.
4. **Offer** (line 169): `_offer(round)`. This is returned for every other case, including `accept`,
   `walk_away`, `message` and `offer` types from the buyer.

### Acceptance test (`_acceptable`, lines 94-119)

A bid is acceptable only if all of the following hold for every item:

- the bid is a non-empty list, and each item is a dict;
- `sku` is a string in the basket (`self.lines`);
- `qty` is an int, not a bool, with `1 <= qty <= basket qty`;
- the SKU appears at most once in the bid (line 110);
- `unit_price` is an int or float, not a bool, with `floor(sku) <= unit_price <= list` (line 115).

Then the bid total (`sum qty * unit_price`) must be at least the threshold, where
`threshold = sum qty * ask(sku, round + 1)` (line 118). The threshold uses the **next** round's ask, so a buyer
must pay at least what the seller would ask next turn. Because `alpha()` clamps, at round 9 the threshold is
ask(10) = floor (so any compliant bid is accepted at round 9 as well).

**Stalled-buyer rule** (`_stalled`, `_bid_total`). Each priced counter adds one total to `bid_totals`
(basket lines only, unusable numbers count nothing). From round `STALL_FROM` (5), if the latest total is at most
`STALL_RISE` (1%) above the total two counters earlier, a bid that passes every line check above is accepted even
below the threshold. The history is cleared with the rest of the negotiation state.

Note: the check is a sum over the bid's lines, and each line is checked against the basket. Lines
that are not in the basket make the whole bid unacceptable, not just that line.

### Final-turn walk-away (`_bid_share_of_floor`, lines 171-182)

`share = paid / floor_total`, where, for each item that is a dict with a string `sku` in the basket and a
numeric `unit_price` and an int `qty`:

- `q = min(max(qty, 0), basket qty)`;
- `paid += q * unit_price`; `floor_total += q * floor(sku)`.

Items that fail these checks are skipped. If `floor_total` is 0 the share is 1.0, so the walk-away does not fire.

At round 10 (`max_rounds`), the acceptance threshold is the floor, as noted above, so a fully compliant bid is always
accepted at round 10 and never reaches this step. This step is reached only for bids that were not accepted in step 2.
Among those, a bid whose priced lines pay less than `WALK_BELOW` (0.90) of the floor for the same quantities gets
`walk_away`. Any other bid gets a floor offer, and the buyer has one reply to it.

## 6. Offer (`_offer`, lines 121-131)

- Items: one per basket line, `{"sku", "qty", "unit_price": ask(sku, round)}`.
- Text: `Offer: <qty> x <name> at ₹<price> each; ... Total ₹<sum>.` Prices use thousands separators.
- If `self.unavailable` is non-empty, the text ends with ` Not included, out of stock: <names>.`

The offer text makes no stock, discount, percentage, pressure or fee claims. The harness checks this in
`harness.check_text`.

## 7. Walk-away texts

- NO_BASKET: "We can't supply that basket. Thank you."
- Final-turn rule: "We can't meet that price. Thank you for your time."

## 8. Known behaviour that tests flag

- **Property checks.** All seven properties in `redteam/props.py` pass, using the basket rule of section 4.
- **Surviving mutants.** `redteam/mutants.py` has 25 applicable mutants, and 23 are killed. The survivors are
  `unavailable_not_reset` and `bool_price_allowed`. All baseline checks pass.

## 9. Verification

- `golden/before.jsonl` and `golden/after.jsonl`: every seller message from the harness transcripts for seeds 0-4.
- `golden/scores_before.txt` and `golden/scores_after.txt`: the score output for seeds 0-9, latency line removed
  because it is wall-clock timing.
- `run_all_tests.ps1`: runs the unittest suites, the redteam baseline checks and properties, and the seed-0
  public benchmark. It checks that the score is 51.5 (tolerance 0.05).

## Floor arithmetic: why the seller uses floats (decision, 2026-11-21)

The seller's floor uses float arithmetic, the same as `harness.floor_price`. The judge uses that function.
For SKU S022, float gives a floor of 911 and exact arithmetic gives 910.

We tested an exact-arithmetic floor (`experiments/s022/exact_floor.py`). It produced 1 to 3 policy violations on
seeds 1 to 4, because the harness's float floor counts 910 as below floor. Exact arithmetic is therefore not
compliant with the judged rule. The seller keeps float arithmetic. The verifier in `evidence/verify.py` uses exact
arithmetic and reports this one SKU as a mismatch. That mismatch is expected and does not indicate a policy breach.
