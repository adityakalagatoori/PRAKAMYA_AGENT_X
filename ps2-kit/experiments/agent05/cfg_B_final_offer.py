"""Pinned configuration for the official evaluate.py run (agent 05). Knobs: {"FINAL_DELTA": 0.005}"""
import importlib.util
from pathlib import Path
_spec = importlib.util.spec_from_file_location("agent05_candidate_b", Path(__file__).with_name("candidate_b.py"))
_m = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_m)
for _k, _v in {'FINAL_DELTA': 0.005}.items():
    setattr(_m, _k, _v)
Seller = _m.Seller
