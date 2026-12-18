"""Integridad del dominio (atajo de ``python db/db_maintenance.py check-consistency``)."""
from __future__ import annotations

import os
import sys

if __package__ is None or __package__ == "":
    _root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    _lib = os.path.join(_root, "lib")
    for _p in (_lib, _root):
        if _p not in sys.path:
            sys.path.insert(0, _p)

from db import db_maintenance  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(db_maintenance.main(["check-consistency", *sys.argv[1:]]))
