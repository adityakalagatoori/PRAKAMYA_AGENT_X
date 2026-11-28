"""Task B3: probe the local backend's exposure in-process (no network listener, no audit file writes).

Checks: a simple cross-origin POST (no preflight) is executed; CORS headers returned for an allowed and
a disallowed origin; the operator-only cost field is served without any credential.
Uses a scratch OUTPUTS dir so ps2-kit/outputs is untouched.
"""
import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import demo_server as srv  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

srv.OUTPUTS = tempfile.mkdtemp(prefix="agent07_sec_")
c = TestClient(srv.app)
res = {}
r = c.post("/api/scenarios/profitable_deal/run", headers={"Origin": "https://attacker.example"})
res["cross_origin_post_status"] = r.status_code
res["cross_origin_post_acao_header"] = r.headers.get("access-control-allow-origin")
r = c.get("/api/health", headers={"Origin": "http://localhost:5173"})
res["allowed_origin_acao"] = r.headers.get("access-control-allow-origin")
r = c.get("/api/health", headers={"Origin": "https://attacker.example"})
res["disallowed_origin_acao"] = r.headers.get("access-control-allow-origin")
r = c.get("/api/policy?include_cost=true")
res["policy_include_cost_status"] = r.status_code
res["policy_exposes_cost"] = "cost" in r.json()["products"][0]
r = c.post("/api/reset")
res["unauthenticated_reset_status"] = r.status_code
print(json.dumps(res, indent=1))
