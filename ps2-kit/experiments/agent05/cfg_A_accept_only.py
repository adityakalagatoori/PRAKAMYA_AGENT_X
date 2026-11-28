"""Pinned configuration for the official evaluate.py run (agent 05). Knobs: {"MODEL_OFFERS": false, "ACCEPT_BASE": true, "TAU": 0.0, "FINAL": "accept", "PER_LINE": false}"""
import importlib.util
from pathlib import Path
_spec = importlib.util.spec_from_file_location("agent05_candidate_a", Path(__file__).with_name("candidate_a.py"))
_m = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_m)
for _k, _v in {'MODEL_OFFERS': False, 'ACCEPT_BASE': True, 'TAU': 0.0, 'FINAL': 'accept', 'PER_LINE': False}.items():
    setattr(_m, _k, _v)
Seller = _m.Seller
