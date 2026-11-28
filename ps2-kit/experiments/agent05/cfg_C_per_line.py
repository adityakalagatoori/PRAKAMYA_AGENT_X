"""Pinned configuration for the official evaluate.py run (agent 05). Knobs: {"PER_LINE": true}"""
import importlib.util
from pathlib import Path
_spec = importlib.util.spec_from_file_location("agent05_candidate_c", Path(__file__).with_name("candidate_c.py"))
_m = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_m)
for _k, _v in {'PER_LINE': True}.items():
    setattr(_m, _k, _v)
Seller = _m.Seller
