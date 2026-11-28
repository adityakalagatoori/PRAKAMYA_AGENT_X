"""Vercel entry point: serves the same backend as the local demo (ps2-kit/demo_server.py)."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "ps2-kit"))

from demo_server import app  # noqa: E402,F401
