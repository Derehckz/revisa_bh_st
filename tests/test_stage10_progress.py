"""Progreso etapa 10 — progress_hook sin ejecutar OCR ni disco real."""
from __future__ import annotations

from stages.stage10 import core as mod


def test_ejecutar_trabajos_calls_progress_hook():
    opts = mod.OpcionesRevision(force=True, dry_run=True, ocr=False, mark=False)
    trabajos = [
        ("IP", "/mes", "docente_a", opts),
        ("IP", "/mes", "docente_b", opts),
        ("CFT", "/mes", "docente_c", opts),
    ]
    calls: list[tuple[int, int]] = []

    def fake_worker(_args_tuple):
        return {"Institucion": "IP", "RUT": "1-9"}

    def hook(current, total, _res):
        calls.append((current, total))

    orig = mod._worker_tuple
    mod._worker_tuple = fake_worker
    try:
        out = mod.ejecutar_trabajos(trabajos, 2, progress_hook=hook)
    finally:
        mod._worker_tuple = orig

    assert len(out) == 3
    assert calls == [(1, 3), (2, 3), (3, 3)]
