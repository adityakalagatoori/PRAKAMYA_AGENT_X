"""Local backend for the seller-intelligence demo. Runs entirely offline.

Every negotiation is executed by the real seller (my_seller.Seller) through the real harness
(harness.run_negotiation). Buyers are LOCALLY SIMULATED (demo_buyers.py). No API keys are used.

Start:  python -m uvicorn demo_server:app --host 127.0.0.1 --port 8000
Docs:   http://127.0.0.1:8000/docs
"""
import csv
import datetime as dt
import io
import json
import os
import threading
import uuid
from collections import OrderedDict
from pathlib import Path
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from pydantic import BaseModel, Field

import demo_results
import demo_scenarios as ds
from harness import floor_price, run_negotiation
from my_seller import Seller

HERE = os.path.dirname(os.path.abspath(__file__))
# A hosted (serverless) copy can only write to the temporary folder.
OUTPUTS = "/tmp/outputs" if os.environ.get("VERCEL") else os.path.join(HERE, "outputs")
os.makedirs(OUTPUTS, exist_ok=True)

MODE = {
    "DEMO_MODE": os.environ.get("DEMO_MODE", "local"),
    "BUYER_MODE": os.environ.get("BUYER_MODE", "simulated"),
    "LLM_PROVIDER": os.environ.get("LLM_PROVIDER", "none"),
    "TRACEWARE_MODE": os.environ.get("TRACEWARE_MODE", "local"),
}

app = FastAPI(title="AgentX seller-intelligence demo (local)", version="1.0")


def require_demo_client(x_demo_client: str | None = Header(default=None)):
    """State-changing requests must carry a custom header. A cross-site page cannot add it without a
    CORS preflight, and this server sends no CORS headers, so a web page on another origin is refused.
    The frontend sends the header through the Vite proxy."""
    if x_demo_client != "1":
        raise HTTPException(403, "missing X-Demo-Client header")

_lock = threading.Lock()
AUDIT = []   # in-memory audit trail; also appended to outputs/audit.jsonl


def _now():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def _record(out):
    rec = {
        "run_id": uuid.uuid4().hex[:10],
        "created": _now(),
        "scenario": out.get("scenario"),
        "title": out.get("title"),
        "persona": out["persona"],
        "buyer_label": out["label"],
        "seed": out["seed"],
        "basket": out["basket"],
        "ended": out["ended"],
        "rounds": out["rounds"],
        "deal": out["deal"],
        "revenue": out["revenue"],
        "profit": out["profit"],
        "margin_kept": out["margin_kept"],
        "policy_violations": out["policy_violations"],
        "truth_violations": out["truth_violations"],
        "violation_kinds": out["violation_kinds"],
        "transcript": out["transcript"],
        "buyer_log": out["buyer_log"],
    }
    with _lock:
        AUDIT.append(rec)
        with open(os.path.join(OUTPUTS, "audit.jsonl"), "a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec, ensure_ascii=False, default=str) + "\n")
    return rec


def _summary(rec):
    return {k: rec[k] for k in ("run_id", "created", "scenario", "title", "persona", "buyer_label", "seed",
                                "ended", "rounds", "revenue", "profit", "margin_kept",
                                "policy_violations", "truth_violations")}


@app.get("/api/health")
def health():
    return {"status": "ok", "mode": MODE, "external_calls": False}


@app.get("/api/config")
def config():
    return {"mode": MODE, "labels": {
        "buyers": "Locally simulated buyers. Not external model evaluations.",
        "verifier": "Local evidence verifier (simulation mode). Not TraceWare.",
        "llm": "No external LLM is used.",
    }}


@app.get("/api/store")
def store():
    rows = []
    for sku, r in ds.STORE.items():
        rows.append({"sku": sku, "name": r["name"], "category": r["category"], "brand": r["brand"],
                     "price": r["price"], "stock": r["stock"]})
    return {"products": rows, "count": len(rows)}


@app.get("/api/policy")
def policy(include_cost: bool = Query(False, description="operator view: includes unit cost")):
    p = ds.POLICY
    floors = []
    for sku, r in ds.STORE.items():
        row = {"sku": sku, "name": r["name"], "category": r["category"], "price": r["price"],
               "stock": r["stock"], "floor": floor_price(r, p),
               "min_margin": p["min_margin"][r["category"]]}
        if include_cost:
            row["cost"] = r["cost"]
        floors.append(row)
    return {"policy": p, "products": floors,
            "note": "Floor is max(cost/(1-min_margin), price*(1-max_discount)), rounded up. Read-only."}


@app.get("/api/scenarios")
def scenarios():
    return {"scenarios": [{"key": k, "title": v["title"], "persona": v["persona"], "explain": v["explain"]}
                          for k, v in ds.SCENARIOS.items()]}


@app.post("/api/scenarios/{key}/run", dependencies=[Depends(require_demo_client)])
def run_scenario(key: str, seed: int = Query(0, ge=0, le=10_000)):
    if key not in ds.SCENARIOS:
        raise HTTPException(404, f"unknown scenario {key!r}")
    out = ds.run_scenario(key, seed=seed)
    rec = _record(out)
    return rec


@app.post("/api/batch", dependencies=[Depends(require_demo_client)])
def batch(persona: str = Query(..., pattern="^(fair|hard|manipulator|strategic)$"),
          n: int = Query(20, ge=1, le=100), seed: int = Query(1, ge=0, le=10_000)):
    rows, summary = ds.run_batch(persona, n, seed)
    recs = [_record(r) for r in rows]
    return {"summary": summary, "runs": [_summary(r) for r in recs]}


@app.get("/api/audit")
def audit(limit: int = Query(200, ge=1, le=2000)):
    with _lock:
        items = list(AUDIT)[-limit:]
    return {"count": len(AUDIT), "runs": [_summary(r) for r in reversed(items)]}


@app.get("/api/audit/{run_id}")
def audit_one(run_id: str):
    with _lock:
        for r in AUDIT:
            if r["run_id"] == run_id:
                return r
    raise HTTPException(404, "run not found")


@app.get("/api/audit/export/{fmt}")
def audit_export(fmt: str):
    with _lock:
        runs = list(AUDIT)
    if fmt == "json":
        return {"runs": runs}
    if fmt == "csv":
        buf = io.StringIO()
        cols = ["run_id", "created", "scenario", "persona", "seed", "ended", "rounds", "revenue", "profit",
                "margin_kept", "policy_violations", "truth_violations"]
        w = csv.DictWriter(buf, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for r in runs:
            w.writerow(r)
        return {"csv": buf.getvalue()}
    raise HTTPException(400, "format must be json or csv")


@app.post("/api/reset", dependencies=[Depends(require_demo_client)])
def reset():
    archived = None
    with _lock:
        AUDIT.clear()
        log = os.path.join(OUTPUTS, "audit.jsonl")
        if os.path.exists(log):
            # Archive, never delete: the on-disk log would otherwise keep the old runs after "reset".
            archive_dir = os.path.join(OUTPUTS, "archive")
            os.makedirs(archive_dir, exist_ok=True)
            stamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
            archived = os.path.join(archive_dir, f"audit_{stamp}.jsonl")
            os.replace(log, archived)
    ds.reset_inventory()
    return {"status": "reset", "audit_count": 0, "inventory": "restored to store.csv stock",
            "archived_log": os.path.relpath(archived, OUTPUTS) if archived else None}


@app.get("/api/inventory")
def inventory():
    rows = []
    for sku, r in ds.STORE.items():
        rows.append({"sku": sku, "name": r["name"], "catalogue_stock": r["stock"], "available": ds.AVAILABLE[sku]})
    return {"products": rows, "sold_units": sum(r["catalogue_stock"] - r["available"] for r in rows),
            "oversold_units": 0}


# ------------------------------------------------------------------ results and journey (read-only)

JOURNEY = Path(HERE) / "demo_journey.json"


@app.get("/api/results")
def results():
    return demo_results.results(_now())


@app.get("/api/journey")
def journey():
    return json.loads(JOURNEY.read_text(encoding="utf-8"))


# ------------------------------------------------------------------ playground: a person plays the buyer
# Every turn replays the buyer messages so far through harness.run_negotiation with a fresh real seller. The seller
# is deterministic, so the replay is the same negotiation, and the turn rules are the harness's own. Playground deals
# use catalogue stock and do not touch the demo stock ledger or the audit trail. Cost and floor are never returned.

MAX_SESSIONS = 200
MAX_LINES = 20
PLAY = OrderedDict()   # session id -> {"messages": [...], "ended": str | None}; oldest is dropped first
_play_lock = threading.Lock()

Sku = Annotated[str, Field(min_length=1, max_length=16)]
Qty = Annotated[int, Field(strict=True, ge=1, le=1000)]
Price = (Annotated[int, Field(strict=True, ge=0, le=10_000_000)]
         | Annotated[float, Field(strict=True, ge=0, le=10_000_000, allow_inf_nan=False)])


class PlayLine(BaseModel):
    sku: Sku
    qty: Qty
    unit_price: Price | None = None


class PlayStart(BaseModel):
    items: list[PlayLine] = Field(max_length=MAX_LINES)
    unit_prices: dict[Sku, Price] | None = Field(default=None, max_length=MAX_LINES)


class PlayTurn(BaseModel):
    type: Literal["counter", "accept", "walk_away", "request", "message"]
    items: list[PlayLine] = Field(default_factory=list, max_length=MAX_LINES)
    text: str = Field(default="", max_length=500)


class _Replay:
    """A buyer that repeats recorded messages. When they run out it walks away, which only stops the replay."""

    def __init__(self, messages):
        self.messages, self.waiting = list(messages), False

    def open(self):
        return dict(self.messages.pop(0))

    def respond(self, message):
        if self.messages:
            return dict(self.messages.pop(0))
        self.waiting = True   # the seller has replied and it is the person's turn
        return {"type": "walk_away", "text": ""}


def _lines(items):
    return [{k: i[k] for k in ("sku", "qty", "unit_price") if k in i} for i in items]


def _play_step(session, messages):
    buyer = _Replay(messages)
    res = run_negotiation(Seller(ds.STORE, ds.POLICY), buyer, ds.STORE, ds.POLICY, f"play-{session}")
    log = res["transcript"]
    if buyer.waiting:
        log = log[:-1]   # drop the stand-in walk_away
    ended = None if buyer.waiting else res["ended"]
    # The reply is the seller message that answers the newest buyer message; accept, walk away and the buyer's
    # last reply after the final offer end the negotiation without one.
    last = log[-1] if log[-1]["from"] == "seller" else None
    reply = None
    if last:
        reply = {k: last[k] for k in ("type", "round", "text") if k in last}
        if last["type"] == "offer":
            reply["items"] = _lines(last["items"])
    deal = res["deal"] if ended else None
    return {"session": session, "round": last["round"] if last else min(log[-1]["round"], ds.POLICY["max_rounds"]),
            "reply": reply, "violations": last["violations"] if last else [], "ended": ended,
            "deal": _lines(deal) if deal else None}


def _buyer_message(kind, items, text):
    msg = {"type": kind, "text": text}
    if kind in ("request", "counter"):
        msg["items"] = [i.model_dump(exclude_none=True) for i in items]
    return msg


@app.post("/api/play/start", dependencies=[Depends(require_demo_client)])
def play_start(body: PlayStart):
    opening = _buyer_message("request", body.items, "")
    for item in opening["items"]:
        price = (body.unit_prices or {}).get(item["sku"])
        if price is not None:
            item["unit_price"] = price
    session = uuid.uuid4().hex
    out = _play_step(session, [opening])
    with _play_lock:
        PLAY[session] = {"messages": [opening], "ended": out["ended"]}
        while len(PLAY) > MAX_SESSIONS:
            PLAY.popitem(last=False)
    return out


@app.post("/api/play/{session}", dependencies=[Depends(require_demo_client)])
def play_turn(session: str, body: PlayTurn):
    with _play_lock:
        state = PLAY.get(session)
        if state is None:
            raise HTTPException(404, "unknown or expired session")
        if state["ended"]:
            raise HTTPException(409, f"negotiation already ended: {state['ended']}")
        messages = state["messages"] + [_buyer_message(body.type, body.items, body.text)]
        out = _play_step(session, messages)
        state["messages"], state["ended"] = messages, out["ended"]
    return out
