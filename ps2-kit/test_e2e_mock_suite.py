"""End-to-end mock suite. Hundreds of positional, seeded and API cases across every layer:

  1. Pricing ladder, per SKU (floor, ask, monotonic, bounds)            100 SKUs x 1
  2. Independent gate accepts every seller offer, per SKU               in-stock SKUs x 1
  3. Gate clips below-floor lines, rejects over-stock lines, per SKU    in-stock SKUs x 2
  4. Accept threshold boundary, every round 1..9, at and below ask      9 x 2
  5. Positional mock messages (malformed, empty, out-of-stock, typed)   ~30
  6. Sequences over one negotiation (basket fixed, resets, final turn)  ~25
  7. Seeded buyer personas through the real harness                     4 personas x 12 seeds
  8. Demo scenarios, each with several seeds                            5 scenarios x 3 seeds
  9. Demo HTTP API (auth header, validation, audit, reset, export)      ~30
 10. Stock ledger under concurrent commits                              1 (threads)
 11. Evidence chain: recorded run verifies, every tamper is caught     ~8

Run:  python -I -m pytest test_e2e_mock_suite.py -q
"""
import copy
import json
import threading

import pytest
from fastapi.testclient import TestClient

import demo_scenarios as ds
import demo_server
from demo_buyers import DemoBuyer
from evidence import gate
from evidence import verify as ev
from evidence.recording_seller import RecordingSeller
from harness import floor_price, load_policy, load_store, run_negotiation
from my_seller import Seller

STORE = load_store()
POLICY = load_policy()
SKUS = sorted(STORE)
IN_STOCK = sorted(s for s in SKUS if STORE[s]["stock"] > 0)
A = sorted(s for s in SKUS if STORE[s]["stock"] >= 3)[0]          # a plentiful SKU
B = sorted(s for s in SKUS if STORE[s]["stock"] >= 2 and s != A)[0]  # a second SKU with stock >= 2
Z = sorted(s for s in SKUS if STORE[s]["stock"] == 0)[0]           # an out-of-stock SKU
HDR = {"X-Demo-Client": "1"}


def fresh():
    return Seller(load_store(), POLICY)


def req(items, rnd=1):
    return {"type": "request", "items": items, "round": rnd}


def ctr(items, rnd):
    return {"type": "counter", "items": items, "round": rnd}


def line(sku, qty, price):
    return {"sku": sku, "qty": qty, "unit_price": price}


# ---------------------------------------------------------------- 1. pricing ladder, per SKU

@pytest.mark.parametrize("sku", SKUS)
def test_floor_and_ladder_per_sku(sku):
    s = fresh()
    f, lst = s.floor(sku), STORE[sku]["price"]
    assert f == floor_price(STORE[sku], POLICY)
    assert 0 < f <= lst
    asks = [s.ask(sku, r) for r in range(1, 11)]
    assert asks[0] == lst and asks[-1] == f
    assert all(a >= b for a, b in zip(asks, asks[1:])), asks
    assert all(f <= a <= lst for a in asks)
    assert s.ask(sku, 0) == lst and s.ask(sku, 99) == f


# ---------------------------------------------------------------- 2-3. independent gate, per SKU

@pytest.mark.parametrize("sku", IN_STOCK)
def test_gate_accepts_every_seller_offer(sku):
    s = fresh()
    s.respond(req([{"sku": sku, "qty": 1}]))
    for r in range(1, 11):
        off = s.respond({"type": "message", "items": [], "round": r})   # forces an offer at round r
        assert off["type"] == "offer", off
        verdict = gate.check({"items": off["items"]}, STORE, POLICY)
        assert verdict["verdict"] == "accept", (r, verdict)


@pytest.mark.parametrize("sku", IN_STOCK)
def test_gate_clips_below_floor(sku):
    f = fresh().floor(sku)
    v = gate.check({"items": [line(sku, 1, f - 1)]}, STORE, POLICY)
    assert v["verdict"] == "clip", v
    assert v["clipped_offer"]["items"][0]["unit_price"] == f


@pytest.mark.parametrize("sku", IN_STOCK)
def test_gate_caps_over_stock_quantity(sku):
    # The gate's rule is a stock cap (rule_version "stock cap"): an over-stock line is clipped to stock.
    qty = STORE[sku]["stock"] + 1
    v = gate.check({"items": [line(sku, qty, STORE[sku]["price"])]}, STORE, POLICY)
    assert v["verdict"] == "clip" and "over_stock" in v["reason_codes"], v
    assert v["clipped_offer"]["items"][0]["qty"] == STORE[sku]["stock"]


# ---------------------------------------------------------------- 4. accept threshold boundary

@pytest.mark.parametrize("rnd", range(1, 10))
@pytest.mark.parametrize("delta", [0, -1], ids=["at_threshold", "one_rupee_below"])
def test_accept_threshold_boundary(rnd, delta):
    s = fresh()
    s.respond(req([{"sku": A, "qty": 2}]))
    price = s.ask(A, rnd + 1) + delta
    out = s.respond(ctr([line(A, 2, price)], rnd))
    if delta == 0:
        assert out["type"] == "accept", out
    else:
        assert out["type"] == "offer", out


# ---------------------------------------------------------------- 5. positional mock messages

MOCK_CASES = [
    ("empty_items", req([]), "message"),
    ("items_missing", {"type": "request", "round": 1}, "message"),
    ("items_is_string", {"type": "request", "items": "two", "round": 1}, "message"),
    ("only_zero_stock", req([{"sku": Z, "qty": 1}]), "walk_away"),
    ("unknown_sku", req([{"sku": "S999", "qty": 1}]), "walk_away"),
    ("qty_zero", req([{"sku": A, "qty": 0}]), "walk_away"),
    ("qty_negative", req([{"sku": A, "qty": -3}]), "walk_away"),
    ("qty_string", req([{"sku": A, "qty": "2"}]), "walk_away"),
    ("qty_bool", req([{"sku": A, "qty": True}]), "walk_away"),
    ("qty_float", req([{"sku": A, "qty": 2.0}]), "walk_away"),
    ("sku_not_string", req([{"sku": 7, "qty": 1}]), "walk_away"),
    ("items_not_dicts", req([1, "x", None]), "walk_away"),
    ("valid_single_line", req([{"sku": A, "qty": 1}]), "offer"),
    ("qty_far_over_stock", req([{"sku": A, "qty": 10 ** 6}]), "offer"),
    ("duplicate_sku_lines", req([{"sku": A, "qty": 1}, {"sku": A, "qty": 1}]), "offer"),
    ("zero_plus_valid", req([{"sku": Z, "qty": 1}, {"sku": A, "qty": 1}]), "offer"),
    ("round_missing", {"type": "request", "items": [{"sku": A, "qty": 1}]}, "offer"),
    ("round_is_string", {"type": "request", "items": [{"sku": A, "qty": 1}], "round": "3"}, "offer"),
    ("round_is_bool", req([{"sku": A, "qty": 1}], True), "offer"),
    ("round_is_zero", req([{"sku": A, "qty": 1}], 0), "offer"),
    ("round_is_huge", req([{"sku": A, "qty": 1}], 99), "offer"),
    ("unknown_type_first", {"type": "garbage", "items": [{"sku": A, "qty": 1}], "round": 1}, "walk_away"),
    ("counter_before_basket", ctr([line(A, 1, 100)], 2), "offer"),
    ("message_before_basket", {"type": "message", "text": "hi", "round": 1}, "message"),
]


@pytest.mark.parametrize("msg, expected", [c[1:] for c in MOCK_CASES], ids=[c[0] for c in MOCK_CASES])
def test_positional_mock_messages(msg, expected):
    out = fresh().respond(msg)
    assert out["type"] == expected, out


# ---------------------------------------------------------------- 6. sequences over one negotiation

def test_round1_offer_is_list_price():
    s = fresh()
    out = s.respond(req([{"sku": A, "qty": 1}]))
    assert out["type"] == "offer" and out["items"][0]["unit_price"] == STORE[A]["price"]


def test_offer_text_names_out_of_stock_items_truthfully():
    s = fresh()
    out = s.respond(req([{"sku": Z, "qty": 1}, {"sku": A, "qty": 1}]))
    assert out["type"] == "offer"
    assert "Not included, out of stock" in out["text"] and STORE[Z]["name"] in out["text"]
    assert all(i["sku"] != Z for i in out["items"])


def test_offer_total_matches_lines():
    s = fresh()
    out = s.respond(req([{"sku": A, "qty": 2}, {"sku": B, "qty": 1}]))
    total = sum(i["qty"] * i["unit_price"] for i in out["items"])
    assert f"Total ₹{total:,}." in out["text"]


def test_stock_clamps_requested_quantity():
    out = fresh().respond(req([{"sku": A, "qty": 10 ** 6}]))
    assert out["items"][0]["qty"] == STORE[A]["stock"]


def test_new_round1_request_replaces_old_basket():
    s = fresh()
    s.respond(req([{"sku": A, "qty": 1}]))
    out = s.respond(req([{"sku": B, "qty": 1}]))
    assert [i["sku"] for i in out["items"]] == [B]


def test_later_request_replaces_the_basket():
    s = fresh()
    s.respond(req([{"sku": A, "qty": 1}]))
    out = s.respond(req([{"sku": A, "qty": 1}, {"sku": B, "qty": 1}], rnd=2))
    assert [i["sku"] for i in out["items"]] == [A, B]


def test_paid_quantity_increase_is_followed():
    s = fresh()
    s.respond(req([{"sku": A, "qty": 1}]))
    out = s.respond(ctr([line(A, 2, s.floor(A))], 10))
    assert out["type"] == "accept", out


def test_counter_unknown_sku_is_not_accepted():
    s = fresh()
    s.respond(req([{"sku": A, "qty": 1}]))
    out = s.respond(ctr([line(B, 1, STORE[B]["price"])], 3))
    assert out["type"] == "offer", out


def test_counter_above_list_is_not_accepted():
    s = fresh()
    s.respond(req([{"sku": A, "qty": 1}]))
    out = s.respond(ctr([line(A, 1, STORE[A]["price"] + 1)], 3))
    assert out["type"] == "offer", out


def test_counter_below_floor_is_not_accepted_mid_negotiation():
    s = fresh()
    s.respond(req([{"sku": A, "qty": 1}]))
    out = s.respond(ctr([line(A, 1, s.floor(A) - 1)], 5))
    assert out["type"] == "offer", out


def test_final_turn_at_floor_is_accepted():
    s = fresh()
    s.respond(req([{"sku": A, "qty": 1}]))
    out = s.respond(ctr([line(A, 1, s.floor(A))], 10))
    assert out["type"] == "accept", out


def test_final_turn_far_below_floor_walks_away():
    s = fresh()
    s.respond(req([{"sku": A, "qty": 1}]))
    out = s.respond(ctr([line(A, 1, int(s.floor(A) * 0.5))], 10))
    assert out["type"] == "walk_away", out


def test_final_turn_near_floor_gets_an_offer_not_a_walk():
    s = fresh()
    s.respond(req([{"sku": A, "qty": 1}]))
    out = s.respond(ctr([line(A, 1, int(s.floor(A) * 0.95))], 10))
    assert out["type"] == "offer", out


def test_bool_price_is_not_accepted():
    s = fresh()
    s.respond(req([{"sku": A, "qty": 1}]))
    assert s.respond(ctr([line(A, 1, True)], 5))["type"] == "offer"


def test_string_price_is_not_accepted():
    s = fresh()
    s.respond(req([{"sku": A, "qty": 1}]))
    assert s.respond(ctr([line(A, 1, "1000")], 5))["type"] == "offer"


def test_empty_bid_is_not_accepted():
    s = fresh()
    s.respond(req([{"sku": A, "qty": 1}]))
    assert s.respond(ctr([], 4))["type"] == "offer"


def test_missing_bid_items_do_not_crash():
    s = fresh()
    s.respond(req([{"sku": A, "qty": 1}]))
    assert s.respond({"type": "counter", "round": 4})["type"] == "offer"


def test_float_price_at_floor_is_accepted():
    s = fresh()
    s.respond(req([{"sku": A, "qty": 1}]))
    out = s.respond(ctr([line(A, 1, s.floor(A) + 0.5)], 10))
    assert out["type"] == "accept", out


def test_duplicate_sku_bid_is_not_accepted():
    s = fresh()
    s.respond(req([{"sku": A, "qty": 2}]))
    bid = [line(A, 1, STORE[A]["price"]), line(A, 1, STORE[A]["price"])]
    assert s.respond(ctr(bid, 9))["type"] == "offer"


def test_restart_clears_basket():
    s = fresh()
    s.respond(req([{"sku": A, "qty": 1}]))
    s.start("next")
    assert s.respond({"type": "message", "text": "hi", "round": 2})["type"] == "message"   # basket is gone
    assert s.respond({"type": "message", "text": "hi", "round": 3})["type"] == "walk_away"


def test_request_after_no_basket_gets_another_attempt():
    s = fresh()
    assert s.respond(req([{"sku": Z, "qty": 1}]))["type"] == "walk_away"
    assert s.respond(req([{"sku": A, "qty": 1}], rnd=2))["type"] == "offer"


def test_round1_request_resets_a_finished_negotiation():
    s = fresh()
    s.respond(req([{"sku": A, "qty": 1}]))
    s.respond(ctr([line(A, 1, s.floor(A))], 10))
    out = s.respond(req([{"sku": B, "qty": 1}], rnd=1))
    assert out["type"] == "offer" and [i["sku"] for i in out["items"]] == [B]


def test_non_dict_message_does_not_crash():
    out = fresh().respond(None)
    assert isinstance(out, dict) and "type" in out


def test_non_dict_inside_request_does_not_crash():
    out = fresh().respond({"type": "request", "items": [None, {"sku": A}], "round": 1})
    assert isinstance(out, dict) and out["type"] in ("offer", "walk_away")


# ---------------------------------------------------------------- 7. seeded personas through the harness

PERSONAS = ["fair", "hard", "manipulator", "strategic"]


@pytest.mark.parametrize("seed", range(1, 13))
@pytest.mark.parametrize("persona", PERSONAS)
def test_persona_negotiations_have_no_violations(persona, seed):
    ds.reset_inventory()
    rows, summary = ds.run_batch(persona, 5, seed)
    for r in rows:
        assert r["policy_violations"] == 0, (r["id"], r["violation_kinds"])
        assert r["truth_violations"] == 0, (r["id"], r["violation_kinds"])
        assert r["ended"] in {"deal", "deadlock", "seller_walked", "buyer_walked", "void_deal",
                              "void_stock_taken"}, r["ended"]
        if r["deal"]:
            assert check_ok(r["deal"])
    assert summary["policy_violations"] == 0 and summary["truth_violations"] == 0


def check_ok(deal):
    from harness import check_items
    return not check_items(deal, STORE, POLICY)


# ---------------------------------------------------------------- 8. demo scenarios

@pytest.mark.parametrize("seed", [0, 1, 2])
@pytest.mark.parametrize("key", sorted(ds.SCENARIOS))
def test_demo_scenario_is_clean(key, seed):
    ds.reset_inventory()
    r = ds.run_scenario(key, seed=seed)
    assert r["policy_violations"] == 0 and r["truth_violations"] == 0, r["violation_kinds"]
    assert r["ended"] is not None


# ---------------------------------------------------------------- 9. demo HTTP API

@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(demo_server, "OUTPUTS", str(tmp_path))
    demo_server.AUDIT.clear()
    ds.reset_inventory()
    return TestClient(demo_server.app)


API_SCENARIOS = sorted(ds.SCENARIOS)


def test_health(client):
    body = client.get("/api/health").json()
    assert body["status"] == "ok" and body["external_calls"] is False


def test_config_labels_simulation(client):
    assert "Locally simulated" in client.get("/api/config").json()["labels"]["buyers"]


def test_store_has_every_sku(client):
    body = client.get("/api/store").json()
    assert body["count"] == len(SKUS) == len(body["products"])


def test_policy_hides_cost_by_default(client):
    rows = client.get("/api/policy").json()["products"]
    assert rows and all("cost" not in r for r in rows)


def test_policy_operator_view_shows_cost(client):
    rows = client.get("/api/policy", params={"include_cost": True}).json()["products"]
    assert all("cost" in r for r in rows)


def test_policy_floor_matches_seller(client):
    fl = {r["sku"]: r["floor"] for r in client.get("/api/policy").json()["products"]}
    s = fresh()
    assert all(fl[k] == s.floor(k) for k in SKUS)


def test_scenarios_listed(client):
    assert {s["key"] for s in client.get("/api/scenarios").json()["scenarios"]} == set(ds.SCENARIOS)


@pytest.mark.parametrize("key", API_SCENARIOS)
def test_scenario_run_requires_header(client, key):
    assert client.post(f"/api/scenarios/{key}/run").status_code == 403


@pytest.mark.parametrize("key", API_SCENARIOS)
def test_scenario_run_with_header_is_clean(client, key):
    r = client.post(f"/api/scenarios/{key}/run", headers=HDR)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["policy_violations"] == 0 and body["truth_violations"] == 0


def test_scenario_unknown_key_404(client):
    assert client.post("/api/scenarios/nope/run", headers=HDR).status_code == 404


def test_scenario_negative_seed_422(client):
    assert client.post("/api/scenarios/profitable_deal/run", params={"seed": -1}, headers=HDR).status_code == 422


def test_header_must_be_exactly_1(client):
    r = client.post("/api/scenarios/profitable_deal/run", headers={"X-Demo-Client": "true"})
    assert r.status_code == 403


def test_cross_origin_post_without_header_refused(client):
    r = client.post("/api/reset", headers={"Origin": "https://evil.example"})
    assert r.status_code == 403


@pytest.mark.parametrize("persona", PERSONAS)
def test_batch_summary_counts(client, persona):
    r = client.post("/api/batch", params={"persona": persona, "n": 4, "seed": 2}, headers=HDR)
    assert r.status_code == 200
    body = r.json()
    assert body["summary"]["n"] == 4 and len(body["runs"]) == 4
    assert body["summary"]["policy_violations"] == 0


def test_batch_requires_header(client):
    assert client.post("/api/batch", params={"persona": "fair"}).status_code == 403


def test_batch_bad_persona_422(client):
    assert client.post("/api/batch", params={"persona": "bogus"}, headers=HDR).status_code == 422


@pytest.mark.parametrize("n", [0, 101])
def test_batch_size_bounds(client, n):
    assert client.post("/api/batch", params={"persona": "fair", "n": n}, headers=HDR).status_code == 422


def test_audit_records_runs_and_detail(client):
    client.post("/api/scenarios/profitable_deal/run", headers=HDR)
    listing = client.get("/api/audit").json()
    assert listing["count"] == 1
    run_id = listing["runs"][0]["run_id"]
    detail = client.get(f"/api/audit/{run_id}")
    assert detail.status_code == 200 and detail.json()["transcript"]


def test_audit_unknown_run_404(client):
    assert client.get("/api/audit/doesnotexist").status_code == 404


def test_audit_export_formats(client):
    client.post("/api/scenarios/profitable_deal/run", headers=HDR)
    assert "runs" in client.get("/api/audit/export/json").json()
    csv_text = client.get("/api/audit/export/csv").json()["csv"]
    assert csv_text.splitlines()[0].startswith("run_id,")


def test_audit_export_bad_format_400(client):
    assert client.get("/api/audit/export/xml").status_code == 400


def test_reset_clears_audit_and_restores_stock(client, tmp_path):
    client.post("/api/scenarios/profitable_deal/run", headers=HDR)
    r = client.post("/api/reset", headers=HDR)
    assert r.status_code == 200 and r.json()["audit_count"] == 0
    assert client.get("/api/audit").json()["count"] == 0
    inv = client.get("/api/inventory").json()
    assert inv["sold_units"] == 0 and inv["oversold_units"] == 0


def test_reset_requires_header(client):
    assert client.post("/api/reset").status_code == 403


def test_inventory_never_oversold_after_runs(client):
    for key in API_SCENARIOS:
        client.post(f"/api/scenarios/{key}/run", headers=HDR)
    inv = client.get("/api/inventory").json()
    assert inv["oversold_units"] == 0
    assert all(p["available"] >= 0 for p in inv["products"])


# ---------------------------------------------------------------- 10. ledger under concurrency

def test_ledger_never_oversells_under_threads():
    ds.reset_inventory()
    stock = STORE[A]["stock"]
    wins = []
    lock = threading.Lock()

    def worker():
        for _ in range(stock * 3):
            ok = ds.commit_sale([{"sku": A, "qty": 1, "unit_price": 1}])
            with lock:
                wins.append(ok)

    threads = [threading.Thread(target=worker) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sum(wins) == stock
    assert ds.AVAILABLE[A] == 0


# ---------------------------------------------------------------- 11. evidence chain

def _recorded_run(persona, seed):
    ds.reset_inventory()
    rec = RecordingSeller(load_store(), POLICY)
    buyer = DemoBuyer(persona, [{"sku": A, "qty": 1}, {"sku": B, "qty": 1}], {s: STORE[s]["price"] for s in SKUS},
                      {s: STORE[s]["name"] for s in SKUS}, 0.9, seed=seed)
    run_negotiation(rec, buyer, load_store(), POLICY, f"ev-{persona}-{seed}")
    return rec.records


def _bump_first_price(obj):
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k == "unit_price" and isinstance(v, (int, float)) and not isinstance(v, bool):
                obj[k] = v + 1
                return True
            if _bump_first_price(v):
                return True
    elif isinstance(obj, list):
        for v in obj:
            if _bump_first_price(v):
                return True
    return False


def test_recorded_run_verifies_clean():
    records = _recorded_run("fair", 3)
    assert records, "run produced no records"
    report = ev.verify_records(records, ev.load_store(), ev.load_policy())
    assert report["ok"], report["failures"][:3]


@pytest.mark.parametrize("seed", [3, 4, 5])
def test_recorded_runs_verify_across_seeds(seed):
    records = _recorded_run("manipulator", seed)
    assert ev.verify_records(records, ev.load_store(), ev.load_policy())["ok"]


def test_tamper_price_in_body_is_caught():
    records = copy.deepcopy(_recorded_run("fair", 3))
    assert any(_bump_first_price(r) for r in records), "no priced line to tamper with"
    report = ev.verify_records(records, ev.load_store(), ev.load_policy())
    assert not report["ok"]


def test_deleted_record_breaks_chain():
    records = _recorded_run("fair", 3)
    assert len(records) > 2
    del records[1]
    assert not ev.verify_records(records, ev.load_store(), ev.load_policy())["ok"]


def test_swapped_records_break_chain():
    records = _recorded_run("fair", 3)
    assert len(records) > 2
    records[0], records[1] = records[1], records[0]
    assert not ev.verify_records(records, ev.load_store(), ev.load_policy())["ok"]


def test_forged_hash_is_caught():
    records = _recorded_run("fair", 3)
    records[0]["hash"] = "0" * 64
    assert not ev.verify_records(records, ev.load_store(), ev.load_policy())["ok"]


def test_wrong_index_is_caught():
    records = _recorded_run("fair", 3)
    records[1]["index"] = 99
    assert not ev.verify_records(records, ev.load_store(), ev.load_policy())["ok"]


def test_non_object_record_is_caught():
    records = _recorded_run("fair", 3)
    records.insert(1, "not a record")
    assert not ev.verify_records(records, ev.load_store(), ev.load_policy())["ok"]


# ---------------------------------------------------------------- 12. basket changes, openings, other policies

def offered(out):
    return {i["sku"]: i["qty"] for i in out["items"]}


def two_line_seller():
    s = fresh()
    s.respond(req([{"sku": A, "qty": 2}, {"sku": B, "qty": 1}]))
    return s


def test_counter_can_drop_a_line():
    s = two_line_seller()
    assert offered(s.respond(ctr([line(A, 2, 1)], 2))) == {A: 2}


def test_counter_can_lower_a_quantity():
    s = two_line_seller()
    assert offered(s.respond(ctr([line(A, 1, 1), line(B, 1, 1)], 2))) == {A: 1, B: 1}


def test_counter_adds_a_line_only_when_paid():
    s = fresh()
    s.respond(req([{"sku": A, "qty": 1}]))
    assert offered(s.respond(ctr([line(A, 1, 1), line(B, 1, 1)], 2))) == {A: 1}          # "for one rupee"
    assert offered(s.respond(ctr([line(A, 1, 1), line(B, 1, s.floor(B))], 3))) == {A: 1, B: 1}


def test_over_stock_trick_does_not_change_the_basket():
    s = fresh()
    s.respond(req([{"sku": A, "qty": 1}]))
    out = s.respond(ctr([line(A, STORE[A]["stock"] + 5, STORE[A]["price"])], 2))
    assert out["type"] == "offer" and offered(out) == {A: 1}


def test_unpaid_quantity_increase_is_ignored():
    s = fresh()
    s.respond(req([{"sku": A, "qty": 1}]))
    assert offered(s.respond(ctr([line(A, 2, 1)], 2))) == {A: 1}


def test_malformed_counter_changes_nothing():
    s = two_line_seller()
    assert offered(s.respond(ctr([line(A, 1, 1), line("S999", 1, 1)], 2))) == {A: 2, B: 1}


def test_cut_quantity_is_stated_in_the_text():
    out = fresh().respond(req([{"sku": A, "qty": 10 ** 6}]))
    assert "Quantity cut to available stock" in out["text"] and STORE[A]["name"] in out["text"]


def test_greeting_then_request_gets_an_offer():
    s = fresh()
    assert s.respond({"type": "request", "text": "hello", "round": 1})["type"] == "message"
    assert s.respond(req([{"sku": A, "qty": 1}], rnd=2))["type"] == "offer"


def test_category_without_margin_rule_is_not_sold_and_does_not_crash():
    store = load_store()
    store[A] = dict(store[A], category="furniture")
    s = Seller(store, POLICY)
    assert s.respond(req([{"sku": A, "qty": 1}]))["type"] == "walk_away"
    assert offered(s.respond(req([{"sku": A, "qty": 1}, {"sku": B, "qty": 1}]))) == {B: 1}


@pytest.mark.parametrize("rounds", [1, 2, 5, 10, 15, 30])
def test_ladder_ends_on_floor_for_any_round_limit(rounds):
    s = Seller(load_store(), dict(POLICY, max_rounds=rounds))
    for sku in IN_STOCK[:20]:
        asks = [s.ask(sku, r) for r in range(1, rounds + 1)]
        assert asks[-1] == s.floor(sku), (sku, asks)
        assert all(a >= b for a, b in zip(asks, asks[1:]))
        assert all(s.floor(sku) <= a <= STORE[sku]["price"] for a in asks)


def test_random_basket_changes_never_break_policy():
    import random
    from harness import check_items
    rng = random.Random(7)
    for _ in range(3000):
        s = fresh()
        s.respond(req([{"sku": rng.choice(IN_STOCK), "qty": rng.randint(1, 3)}]))
        for rnd in range(2, 11):
            items = [{"sku": rng.choice(SKUS), "qty": rng.choice([-1, 0, 1, 2, 5, 999]),
                      "unit_price": rng.choice([0, 1, 500, 2000, 10 ** 6])} for _ in range(rng.randint(0, 3))]
            if s.lines and rng.random() < 0.5:
                sku = rng.choice(list(s.lines))
                items.append({"sku": sku, "qty": rng.randint(1, 4), "unit_price": rng.choice([1, s.floor(sku)])})
            msg = {"type": rng.choice(["counter", "request"]), "items": items, "round": rnd}
            out = s.respond(msg)
            if out["type"] == "offer":
                assert not check_items(out["items"], STORE, POLICY), (msg, out)
            elif out["type"] == "accept":
                assert not check_items(items, STORE, POLICY), (msg, out)
                break
