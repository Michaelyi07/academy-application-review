"""Probe: fallback must not load SQLAlchemy (genuinely self-contained)."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

BLOCK = "\n".join([
    "import sys",
    "class Block:",
    "    def find_module(self, name, path=None):",
    "        if name.split('.')[0] == 'sqlalchemy': return self",
    "    def load_module(self, name): raise ImportError('blocked')",
    "sys.meta_path.insert(0, Block())",
    "sys.path.insert(0, r'" + str(ROOT) + "')",
    "import sqlite_fallback",
    "print('OK')",
])
PROBE = "\n".join([
    "import sys",
    "before=set(sys.modules)",
    "sys.path.insert(0, r'" + str(ROOT) + "')",
    "import sqlite_fallback",
    "heavy=[m for m in set(sys.modules)-before if m.split('.')[0] in ('sqlalchemy','fastapi','psycopg2')]",
    "print('HEAVY=' + repr(heavy))",
])


def test_no_heavy_dependency():
    r = subprocess.run([sys.executable, "-c", PROBE], capture_output=True, text=True, cwd=str(ROOT))
    assert r.returncode == 0 and "HEAVY=[]" in r.stdout, (r.stdout, r.stderr)


def test_runs_with_sqlalchemy_blocked():
    r = subprocess.run([sys.executable, "-c", BLOCK], capture_output=True, text=True, cwd=str(ROOT))
    assert r.returncode == 0 and "OK" in r.stdout, (r.stdout, r.stderr)
