"""Repara datos ya guardados (atajo de ``python db/db_maintenance.py reparar``).

Uso:
    python scripts/db_reparar_consistencia.py            # sólo muestra lo que haría
    python scripts/db_reparar_consistencia.py --aplicar  # guarda los cambios
"""
from __future__ import annotations

import os
import sys

_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
for _p in (_REPO, os.path.join(_REPO, "lib")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from db import db_maintenance  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(db_maintenance.main(["reparar", *sys.argv[1:]]))
