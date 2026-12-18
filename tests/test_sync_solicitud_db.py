"""Sync Solicitud.xlsx → PostgreSQL al generar paso 0."""
from __future__ import annotations

from unittest.mock import patch

from stages.stage0 import core as generar_solicitud


def test_sync_solicitud_a_db_ok():
    with (
        patch("db.import_excel_snapshot.detect_solicitud_sheet", return_value="Sheet1"),
        patch(
            "db.import_excel_snapshot.run_import",
            return_value={
                "boletas_insertadas": 10,
                "boletas_actualizadas": 2,
                "errores": 0,
            },
        ),
    ):
        out = generar_solicitud.sync_solicitud_a_db("x.xlsx", mes="Julio", año=2026)
    assert out["ok"] is True
    assert out["boletas_insertadas"] == 10
    assert out["boletas_actualizadas"] == 2


def test_sync_solicitud_a_db_soft_fail():
    with patch(
        "db.import_excel_snapshot.detect_solicitud_sheet",
        side_effect=RuntimeError("db down"),
    ):
        out = generar_solicitud.sync_solicitud_a_db("x.xlsx", mes="Julio", año=2026)
    assert out["ok"] is False
    assert "db down" in (out["error"] or "")
