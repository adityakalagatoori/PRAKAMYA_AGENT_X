"""TraceWare claim verification adapter (Rezolve Labs).

Endpoint, headers and body follow the TraceWare example in the starter kit README (the only
TraceWare documentation available to us):
    POST https://api.rezolvelabs.com/api/v1/traceware/verify
    header  X-API-KEY: <key>
    body    {"id", "sessionId", "userId", "metadata": {"merchant_id"}, "output", "observations": [...]}
    reply   result.decision  in  PASS | WARN | REGENERATE | BLOCK

The official TraceWare docs (rezolvelabs.com) returned HTTP 403 when fetched, so anything beyond
the README example is NOT verified. In particular the response fields other than result.decision,
the error format and the credit cost per call are unknown. See docs/traceware_integration.md.

Configuration (environment only; keys are never printed, logged or written to disk):
    TRACEWARE_ENABLED   "1" to call the API. Anything else means disabled.
    REZOLVE_API_KEY     API key
    REZOLVE_MERCHANT_ID merchant id, sent in metadata.merchant_id
    TRACEWARE_URL       optional override of the endpoint

Failure policy (fail closed): if the call is disabled, times out, fails authentication or returns
an unknown decision, the result is INDETERMINATE and the caller must not send unverified claims.
"""
import json
import os
import urllib.error
import urllib.request
import uuid
from dataclasses import dataclass, field

DEFAULT_URL = "https://api.rezolvelabs.com/api/v1/traceware/verify"
TIMEOUT_S = 10
DECISIONS = {"PASS", "WARN", "REGENERATE", "BLOCK"}


@dataclass
class Verdict:
    status: str                    # "PASS" | "WARN" | "REGENERATE" | "BLOCK" | "INDETERMINATE" | "DISABLED"
    reason: str = ""
    raw: dict = field(default_factory=dict)

    @property
    def sendable(self) -> bool:
        """Only a PASS (or WARN, which the caller may choose to accept) may be sent unchanged."""
        return self.status in ("PASS", "WARN")


def config_from_env(env=None):
    env = os.environ if env is None else env
    return {
        "enabled": env.get("TRACEWARE_ENABLED", "") == "1",
        "api_key": env.get("REZOLVE_API_KEY", ""),
        "merchant_id": env.get("REZOLVE_MERCHANT_ID", ""),
        "url": env.get("TRACEWARE_URL") or DEFAULT_URL,
    }


def build_observations(actions, attempt_id):
    """Recorded tool actions in the README's SPAN format. actions: list of dicts with 'name' and 'attributes'."""
    obs = []
    for i, a in enumerate(actions):
        obs.append({
            "id": f"{attempt_id}-{i}",
            "type": "SPAN",
            "name": a["name"],
            "metadata": {"attributes": {f"func.arg.{k}": str(v) for k, v in a["attributes"].items()}},
        })
    return obs


class TraceWareClient:
    def __init__(self, config=None, opener=None):
        self.cfg = config or config_from_env()
        self._opener = opener or urllib.request.urlopen

    def verify(self, output_text, actions, session_id, user_id="buyer"):
        """Verify one outgoing seller message against the actions the seller recorded for it."""
        if not self.cfg["enabled"]:
            return Verdict("DISABLED", "TRACEWARE_ENABLED is not 1")
        if not self.cfg["api_key"] or not self.cfg["merchant_id"]:
            return Verdict("INDETERMINATE", "REZOLVE_API_KEY or REZOLVE_MERCHANT_ID missing")
        if not output_text:
            return Verdict("INDETERMINATE", "no output text to verify")
        if not actions:
            # A claim with no recorded action is unsupported evidence; do not send it.
            return Verdict("INDETERMINATE", "no recorded tool actions (missing evidence)")

        attempt = f"v-{uuid.uuid4().hex[:12]}"   # fresh id per call: a repeated id returns the first decision
        body = {
            "id": attempt,
            "sessionId": str(session_id),
            "userId": str(user_id),
            "metadata": {"merchant_id": self.cfg["merchant_id"]},
            "output": output_text,
            "observations": build_observations(actions, attempt),
        }
        req = urllib.request.Request(
            self.cfg["url"], data=json.dumps(body).encode("utf-8"), method="POST",
            headers={"content-type": "application/json", "x-api-key": self.cfg["api_key"]})
        try:
            with self._opener(req, timeout=TIMEOUT_S) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code in (401, 403):
                return Verdict("INDETERMINATE", f"authentication failed (HTTP {e.code})")
            return Verdict("INDETERMINATE", f"HTTP {e.code}")
        except TimeoutError:
            return Verdict("INDETERMINATE", "timeout")
        except (urllib.error.URLError, OSError) as e:
            return Verdict("INDETERMINATE", f"network error: {type(e).__name__}")
        except ValueError:
            return Verdict("INDETERMINATE", "reply is not JSON")

        decision = ((data or {}).get("result") or {}).get("decision")
        if decision not in DECISIONS:
            return Verdict("INDETERMINATE", "missing or unknown decision", raw=data)
        return Verdict(decision, "", raw=data)
