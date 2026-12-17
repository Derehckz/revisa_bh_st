"""El paso 2 cuenta archivos distintos, no cada sobrescritura."""
from __future__ import annotations

import os
import sys
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import patch

_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
_LIB = os.path.join(_REPO, "lib")
if _LIB not in sys.path:
    sys.path.insert(0, _LIB)

from stages.stage2 import extraction  # noqa: E402


class _Ui:
    def progress(self, *args, **kwargs):
        return None

    def emit(self, *args, **kwargs):
        return None

    def log(self, *args, **kwargs):
        return None


class _Att:
    def __init__(self, name: str):
        self.FileName = name

    def SaveAsFile(self, path: str) -> None:
        with open(path, "wb") as f:
            f.write(b"x")


def test_guardar_adjuntos_cuenta_archivo_distinto(tmp_path, monkeypatch):
    monkeypatch.setattr(extraction.cfg, "CARPETA_BASE", str(tmp_path))
    fecha = datetime(2026, 12, 10)
    msg = SimpleNamespace(ReceivedTime=fecha)
    ruta = os.path.join(str(tmp_path), "2026", "Diciembre", "bhe_1-1.xml")
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    att = _Att("bhe_1-1.xml")
    with patch.object(extraction.utils, "resolver_conflicto", return_value=ruta):
        with patch.object(extraction.file_repository, "get_or_create_periodo", return_value=1):
            with patch.object(extraction.file_repository, "save_archivo_event"):
                stats = extraction.guardar_adjuntos(
                    _Ui(),
                    [(att, ruta, msg), (att, ruta, msg)],
                    politica_duplicados="S",
                )
    assert stats["guardados"] == 1
    assert stats["xml"] == 1
    assert stats["pdf"] == 0
