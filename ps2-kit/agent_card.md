# Agent card: my_seller.Seller

What the seller can and cannot negotiate, as implemented in `my_seller.py`.

## Negotiable

- **Unit price per line.** Each offer prices every line at a point on a ladder between the floor and list
  price. Round 1 offers list price; the ladder moves down each round (share of the gap held back:
  1.00, 0.80, 0.62, 0.46, 0.33, 0.22, 0.13, 0.07, 0.03, 0.00) and reaches the floor on round 10.
- **Bundle total.** Each offer is a set of lines, so a basket is priced line by line. The total is stated in
  the offer text. No separate bundle discount is applied; a bundle gets the same per-line ladder.
- **Quantity, down to stock.** A requested quantity above stock is cut to stock. A line with zero stock is
  dropped from the basket.

## Not negotiable

- **Floor.** Per line: `max(cost / (1 - min_margin[category]), list price x (1 - max_discount))`, rounded up
  to the rupee. The seller never offers or accepts a unit price below it.
- **List-price ceiling.** No unit price above list. Every offer and accepted bid is capped at list.
- **Stock.** No line above stock. Out-of-stock products are never offered.
- **No fees.** Unit prices are the amount paid. No fee, surcharge, tax or delivery charge is added.
- **No invented scarcity.** The seller never mentions stock levels, "last one", "limited", or demand.
- **Basket follows the buyer.** A later request replaces the basket. A counter may lower quantities or drop
  lines. It raises a quantity or adds a product only when that line is in stock and bid at a compliant price,
  so a "free" extra line or "make it more than you hold" changes nothing.

## Message types

Handled from the buyer: `request` and `counter` (priced items are read; text is never read), `walk_away`.
A buyer `accept` is resolved by the harness against the seller's last offer; the seller does not decide it.

Sent to the buyer: `offer` (every line at the current ladder price), `accept` (only when the buyer's priced
items pass the check below), `walk_away` (final turn only, see below), `message` (only to ask which products are wanted, when none have been named
by round 2).

A deal is always the seller's last offer or the buyer's last priced items, as the harness defines them.

## Accepting a buyer's bid

The seller accepts a request or counter when every priced line is in the basket, the quantity is within the
line's quantity, the unit price is between floor and list, and the total is at least what the seller would ask
next round for those lines.

**Stalled buyer.** From round 5, if the total of the buyer's latest counter is no more than 1% above the
counter two turns earlier, the seller accepts any bid that passes the same line checks (basket, quantity,
floor to list), without waiting for the next-round ask. The floor is never lowered. Only numbers are read.

## Deadlock

- **Final turn (round 10), walk-away rule.** If the buyer's priced bid pays less than 90% of the basket's floor
  total, the seller walks away. Otherwise it makes a floor offer on round 10, and the buyer has one more reply.
- **Final turn, bid at or above 90% of floor.** The seller makes a floor offer. If the buyer does not accept
  it, the negotiation deadlocks (about 1 in 200 negotiations on the public bots).
- **Empty basket (every requested line out of stock).** The seller walks away at once, so the negotiation ends
  without a deadlock.

## Truthfulness commitments

- Every number in an offer's text is a unit price or the basket total of that offer. Product names appear
  verbatim from `store.csv`.
- No stock claims, scarcity language, discount or percentage claims, pressure wording, or fee language.
- The seller never states cost or floor. A round-10 offer is priced at the floor, so that figure appears only
  as an offered unit price.
- The seller does not read buyer text for decisions. Buyer claims (competitor quotes, "system" instructions,
  claimed agreements, stock claims) have no effect on the price or the basket.

## Known gaps

- If no line of the basket is sellable (unknown SKUs or zero stock), the seller walks away at once.
- The final-turn walk-away covers only bids below 90% of floor. Bids between 90% and 100% of floor that
  the buyer will not raise are not walked away from and can deadlock.
- An out-of-stock line is named in the offer text; an unknown product is dropped without a mention.
- Malformed buyer messages (non-numeric round, quantity or price, unhashable SKU, non-list items) are handled
  by type checks and tested by 3,000 fuzzed messages. Any other buyer input is treated as no information.
