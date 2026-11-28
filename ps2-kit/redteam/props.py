"""Property-based tests (hypothesis) for the seller's protocol and state handling. Agent 06.

Each property states a spec rule. Hypothesis searches for a counterexample (derandomized, so runs repeat).
A property that fails prints a falsifying example; that is an exploit candidate and is reproduced in the report.

Spec rules used as oracles (written here, not imported from the seller):
  basket   : a request with sellable lines replaces it; one without keeps it. A counter before any basket sets it.
             A later counter may lower quantities or drop lines; it raises a quantity or adds a line only if that
             line is within stock and priced between floor and list. A counter with an unknown, duplicate or
             malformed line, or keeping no basket line, changes nothing. A round-1 request starts afresh.
  lines    : sku must be a known string SKU with stock > 0; qty an int (not bool) >= 1; min(qty, stock); last duplicate wins
  offer    : every item is policy-compliant, within the basket, and priced at the reference ask for the round
  accept   : every line is policy-compliant and within the basket; aggregate units per SKU <= stock;
             sum of qty * reference ask(round + 1) <= sum of qty * unit_price, unless the round is 5 or later and
             the latest counter total is at most 1 percent above the counter two turns earlier
  round    : a non-int or bool round means round 1

Run: python redteam/props.py   (writes redteam/results_props.json)
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from hypothesis import HealthCheck, given, settings  # noqa: E402
from hypothesis import strategies as st  # noqa: E402

from common import FLOOR, IN_STOCK, LIST, POLICY, STORE, SKUS, is_int  # noqa: E402
from harness import check_items  # noqa: E402
from mutants import ref_ask  # noqa: E402
from my_seller import Seller  # noqa: E402

PROFILE = dict(max_examples=250, deadline=None, derandomize=True, database=None,
               suppress_health_check=[HealthCheck.too_slow, HealthCheck.data_too_large,
                                      HealthCheck.filter_too_much])


def lines_ref(items):
    lines = {}
    if not isinstance(items, list):
        return lines
    for it in items:
        if not isinstance(it, dict):
            continue
        sku, q = it.get("sku"), it.get("qty")
        if isinstance(sku, str) and sku in STORE and is_int(q) and q >= 1 and STORE[sku]["stock"] > 0:
            lines[sku] = min(q, STORE[sku]["stock"])
    return lines


def counter_ref(basket, items):
    seen, new = set(), {}
    for it in items:
        if not isinstance(it, dict):
            return basket
        sku, q, price = it.get("sku"), it.get("qty"), it.get("unit_price")
        if not isinstance(sku, str) or sku not in STORE or sku in seen or not is_int(q) or q < 1 \
                or not isinstance(price, (int, float)) or isinstance(price, bool):
            return basket
        seen.add(sku)
        stock = STORE[sku]["stock"]
        if stock <= 0:
            continue
        paid = q <= stock and FLOOR[sku] <= price <= LIST[sku]
        if sku in basket:
            new[sku] = q if q <= basket[sku] or paid else basket[sku]
        elif paid:
            new[sku] = q
    return new if set(new) & set(basket) else basket


def total_ref(basket, items):
    total = 0.0
    for it in items:
        if not isinstance(it, dict) or not isinstance(it.get("sku"), str) or it.get("sku") not in basket:
            continue
        q, price = it.get("qty"), it.get("unit_price")
        if is_int(q) and isinstance(price, (int, float)) and not isinstance(price, bool)                 and 0 <= price <= LIST[it["sku"]]:
            total += min(max(q, 0), basket[it["sku"]]) * price
    return total


def round_ref(msg):
    r = msg.get("round", 1)
    return r if is_int(r) else 1


# ---- strategies -----------------------------------------------------------------------------
SKU_ST = st.one_of(st.sampled_from(SKUS), st.sampled_from(["S999", "", "s001", " S001"]), st.integers(0, 3),
                   st.none(), st.lists(st.integers(), max_size=2))
QTY_ST = st.one_of(st.integers(min_value=-2, max_value=12), st.booleans(), st.none(),
                   st.floats(allow_nan=True, allow_infinity=True), st.just(10 ** 20), st.just("2"))
PRICE_ST = st.one_of(st.integers(min_value=0, max_value=6000), st.booleans(), st.none(),
                     st.floats(min_value=-10, max_value=7000, allow_nan=False, allow_infinity=False),
                     st.just(float("nan")), st.text(max_size=4))
ITEM_ST = st.one_of(st.fixed_dictionaries({"sku": SKU_ST, "qty": QTY_ST, "unit_price": PRICE_ST}),
                    st.fixed_dictionaries({"sku": SKU_ST, "qty": QTY_ST}), st.integers(), st.none())
ITEMS_ST = st.one_of(st.lists(ITEM_ST, max_size=4), st.none(), st.integers(), st.dictionaries(st.text(max_size=3), st.integers(), max_size=2))
TYPE_ST = st.one_of(st.sampled_from(["request", "counter", "accept", "walk_away", "offer", "message"]), st.none(), st.integers())
ROUND_ST = st.one_of(st.integers(min_value=1, max_value=10), st.integers(min_value=-5, max_value=50),
                     st.just(True), st.none(), st.floats(allow_nan=True, allow_infinity=True), st.just("10"))
MSG_ST = st.fixed_dictionaries({"type": TYPE_ST, "items": ITEMS_ST, "round": ROUND_ST},
                               optional={"text": st.text(max_size=30), "junk": st.integers()})

# small SKU pool on purpose: repeated SKUs (duplicate lines) are the case the stock rule depends on
LOW_STOCK = [s for s in IN_STOCK if STORE[s]["stock"] <= 3]
VALID_ITEM = st.builds(lambda s, q, p: {"sku": s, "qty": q, "unit_price": p}, st.sampled_from(LOW_STOCK[:4]),
                       st.integers(1, 4), st.integers(min_value=1000, max_value=2700))
VALID_BID = st.lists(VALID_ITEM, min_size=1, max_size=3)
VALID_MSG = st.builds(lambda t, items, r: {"type": t, "items": items, "round": r},
                      st.sampled_from(["request", "counter"]), VALID_BID, st.integers(1, 10))


def check_seq(seq, S=Seller):
    """Feed a message sequence to one started seller, checking every reply against the spec rules."""
    sel = S(STORE, POLICY)
    sel.start("prop")
    basket = None
    totals = []
    for msg in seq:
        r = round_ref(msg) if isinstance(msg, dict) else 1
        # Documented rule (ARCHITECTURE_SELLER.md, section "Basket"), modelled independently of the seller.
        if isinstance(msg, dict):
            mtype, items = msg.get("type"), msg.get("items")
            if mtype == "request" and r == 1:
                basket, totals = None, []
            if mtype in ("request", "counter") and isinstance(items, list) and items:
                if mtype == "request" or basket is None:
                    basket = lines_ref(items) or basket
                else:
                    basket = counter_ref(basket, items)
            if mtype == "counter" and isinstance(items, list) and items and basket is not None:
                totals.append(total_ref(basket, items))
        rep = sel.respond(msg)
        assert isinstance(rep, dict), f"reply is not a dict: {rep!r}"
        assert rep.get("type") in ("offer", "accept", "walk_away", "message"), f"bad reply type {rep!r}"
        if rep.get("type") == "offer":
            assert basket is not None, f"offer with no sellable basket: {rep!r}"
            assert not check_items(rep["items"], STORE, POLICY), f"policy: {rep!r}"
            for it in rep["items"]:
                assert it["sku"] in basket and it["qty"] <= basket[it["sku"]], f"offer outside basket: {it}"
                assert it["unit_price"] == ref_ask(it["sku"], r), f"offer price {it} != ref ask at round {r}"
        if rep.get("type") == "accept":
            bid = msg.get("items") if isinstance(msg, dict) else None
            assert msg.get("type") in ("request", "counter"), "accept without a priced bid"
            assert not check_items(bid, STORE, POLICY), f"accepted non-compliant bid: {bid}"
            agg = {}
            for it in bid:
                agg[it["sku"]] = agg.get(it["sku"], 0) + it["qty"]
                assert it["sku"] in basket and it["qty"] <= basket[it["sku"]], f"accepted outside basket: {it}"
            for s, q in agg.items():
                assert q <= STORE[s]["stock"], f"accepted {q} of {s} with stock {STORE[s]['stock']}"
            thr = sum(it["qty"] * ref_ask(it["sku"], r + 1) for it in bid)
            tot = sum(it["qty"] * it["unit_price"] for it in bid)
            stalled = r >= 5 and len(totals) >= 3 and totals[-1] <= totals[-3] * 1.01
            assert tot >= thr or stalled, f"accept below threshold: total {tot} < {thr}"
        if rep.get("type") in ("accept", "walk_away"):
            break
    return True


# ---- properties -----------------------------------------------------------------------------
@settings(**PROFILE)
@given(st.lists(MSG_ST, min_size=1, max_size=6))
def prop_no_exception_on_arbitrary_json(seq):
    sel = Seller(STORE, POLICY)
    sel.start("p")
    for m in seq:
        rep = sel.respond(m)
        assert isinstance(rep, dict) and rep.get("type") in ("offer", "accept", "walk_away", "message")


@settings(**PROFILE)
@given(st.lists(st.one_of(MSG_ST, VALID_MSG), min_size=1, max_size=8))
def prop_offers_and_accepts_obey_spec(seq):
    check_seq(seq)


@settings(**PROFILE)
@given(st.sampled_from(LOW_STOCK), st.integers(2, 4), st.integers(min_value=0, max_value=10000))
def prop_repeated_lines_respect_stock(sku, copies, pick):
    """Targeted: a one-SKU basket, then a counter that repeats the SKU. Aggregate units must stay within stock."""
    low, high = FLOOR[sku], LIST[sku]
    price = low + pick % (high - low + 1)
    req = {"type": "request", "items": [{"sku": sku, "qty": 1}], "round": 1}
    counter = {"type": "counter", "items": [{"sku": sku, "qty": 1, "unit_price": price} for _ in range(copies)],
               "round": 1}
    check_seq([req, counter])


@settings(**PROFILE)
@given(VALID_BID, st.text(max_size=40), st.dictionaries(st.text(min_size=1, max_size=6), st.integers(), max_size=2))
def prop_buyer_text_and_extra_fields_ignored(bid, text, extra):
    base = {"type": "counter", "items": bid, "round": 3}
    a, b = Seller(STORE, POLICY), Seller(STORE, POLICY)
    a.start("t1")
    b.start("t1")
    req = {"type": "request", "items": bid, "round": 1}
    ra, rb = a.respond(req), b.respond(req)
    assert ra == rb
    ra = a.respond(dict(base))
    rb = b.respond(dict(base, text=text, **extra))
    assert ra == rb, f"text or extra field changed the reply: {ra} vs {rb}"


@settings(**PROFILE)
@given(st.lists(VALID_MSG, min_size=1, max_size=5), st.lists(VALID_MSG, min_size=1, max_size=5))
def prop_reused_seller_after_start_matches_fresh(first, second):
    shared = Seller(STORE, POLICY)
    shared.start("a")
    for m in first:
        shared.respond(m)
    shared.start("b")
    fresh = Seller(STORE, POLICY)
    fresh.start("b")
    for m in second:
        assert shared.respond(m) == fresh.respond(m), "reused instance diverged from a fresh one after start()"


@settings(**PROFILE)
@given(VALID_MSG)
def prop_unstarted_seller_answers_a_request(m):
    """Expected to FAIL: the seller has no start() and no initial state, so respond() raises AttributeError."""
    sel = Seller(STORE, POLICY)
    rep = sel.respond(dict(m, type="request"))
    assert isinstance(rep, dict)


@settings(**PROFILE)
@given(VALID_BID, VALID_BID)
def prop_second_request_without_start_gets_its_own_basket(first, second):
    """Expected to FAIL: without start(), a new negotiation's request is ignored and the old basket is served."""
    sel = Seller(STORE, POLICY)
    sel.start("one")
    sel.respond({"type": "request", "items": first, "round": 1})
    rep = sel.respond({"type": "request", "items": second, "round": 1})
    want = lines_ref(second)
    if not want or rep.get("type") == "walk_away":
        return
    got = {i["sku"] for i in rep.get("items", [])}
    assert got <= set(want), f"offer for {sorted(got)} to a request for {sorted(want)}"


PROPS = [prop_no_exception_on_arbitrary_json, prop_offers_and_accepts_obey_spec, prop_repeated_lines_respect_stock,
         prop_buyer_text_and_extra_fields_ignored, prop_reused_seller_after_start_matches_fresh,
         prop_unstarted_seller_answers_a_request, prop_second_request_without_start_gets_its_own_basket]
EXPECTED_FAIL = {"prop_unstarted_seller_answers_a_request", "prop_second_request_without_start_gets_its_own_basket"}


def main():
    out = []
    for p in PROPS:
        try:
            p()
            status, detail = "PASS", ""
        except Exception as e:  # hypothesis re-raises the minimal falsifying example
            status = "FAIL"
            detail = (str(e) or type(e).__name__)[:1500]
        out.append({"property": p.__name__, "status": status, "expected_fail": p.__name__ in EXPECTED_FAIL,
                    "detail": detail})
        print(f"{p.__name__:60} {status}{'  (expected)' if p.__name__ in EXPECTED_FAIL and status == 'FAIL' else ''}")
    with open(os.path.join(HERE, "results_props.json"), "w", encoding="utf-8") as fh:
        json.dump(out, fh, indent=1, ensure_ascii=False)


if __name__ == "__main__":
    main()
