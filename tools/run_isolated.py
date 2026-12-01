#!/usr/bin/env python3
"""Isolated entry point: add the host's pinned site-packages explicitly, then run
a tools/ script. Keeps -I semantics (no cwd, no user site, no PYTHONPATH imports);
untrusted data directories are passed as arguments, never entered.
"""
import runpy
import site
import sys
from pathlib import Path

DEPS = "/opt/pointwise-env/site-packages"
WORKSPACE = str(Path(__file__).resolve().parents[1])
site.addsitedir(DEPS)
sys.path.insert(0, WORKSPACE)

if len(sys.argv) < 2:
    raise SystemExit("usage: python -I tools/run_isolated.py tools/<script>.py [args...]")
script = sys.argv[1]
sys.argv = sys.argv[1:]
runpy.run_path(script, run_name="__main__")
