"""Reabrir un período lo deja abierto y con el informe descongelado."""
from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import patch

import period_close
from helpers import sesiones_sqlite_en_memoria

from db.models import Periodo


def test_reabrir_limpia_informe_congelado_y_conserva_cierre():
    Session = sesiones_sqlite_en_memoria()
    cerrado = datetime(2026, 12, 31, tzinfo=UTC)
    with Session() as s:
        s.add(
            Periodo(
                anio=2026, mes_num=11, mes_nombre="Noviembre", estado="cerrado",
                closed_at=cerrado, informe_frozen_at=cerrado,
            )
        )
        s.commit()

    with patch.object(period_close, "SessionLocal", Session), patch.object(period_close.audit, "record_event"):
        out = period_close.reopen_period(2026, "noviembre", operator="qa")

    assert out["status"] == "abierto"
    with Session() as s:
        p = s.query(Periodo).one()
    assert p.estado == "abierto"
    assert p.informe_frozen_at is None
    assert p.closed_at is not None
