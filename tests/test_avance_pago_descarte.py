"""Avance: código del motivo de descarte y estado de pago por fila leído del Excel."""
from __future__ import annotations

import pandas as pd
import pytest
from stages.docente_mensajes import codigo_descarte

from db.payment_repository import (
    PAGADO_AVISADO,
    PAGADO_AVISO_ERROR,
    PAGADO_SIN_AVISO,
    estados_pago_por_fila,
)


@pytest.mark.parametrize(
    ("observacion", "codigo"),
    [
        (None, None),
        ("   ", None),
        ("Boleta con glosa PROVISIONADO no corresponde a este mes", "glosa_provisionado"),
        ("Revisión glosa/provisión", "glosa_provisionado"),
        ("La boleta 123 ya quedó asociada a otra fila", "asignada_otra_solicitud"),
        ("Monto $200.000, pero esta solicitud es por $180.000", "monto_distinto"),
        ("Monto distinto al solicitado", "monto_distinto"),
        ("Razón social distinta en el receptor", "razon_social_distinta"),
        ("RUT receptor no coincide", "razon_social_distinta"),
        ("RUT emisor no coincide con el docente", "rut_emisor_distinto"),
        ("Archivo ilegible", "otro"),
    ],
)
def test_codigo_descarte(observacion, codigo):
    assert codigo_descarte(observacion) == codigo


def _solicitud() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {"EMPLID": "111111111", "numeroBoleta_XML": "45", "Estado_Recepcion": "RECIBIDO"},
            {"EMPLID": "111111111", "numeroBoleta_XML": "46", "Estado_Recepcion": "RECIBIDO"},
            {"EMPLID": "222222222", "numeroBoleta_XML": "", "Estado_Recepcion": "RECIBIDO"},
            {"EMPLID": "333333333", "numeroBoleta_XML": "", "Estado_Recepcion": "NO RECIBIDO"},
        ]
    )


def test_estados_pago_cruza_por_rut_y_folio():
    pagos = pd.DataFrame(
        [
            {"ID": "11.111.111-1", "Número Boleta": "46", "Correo Enviado": "✅ Enviado 10/12", "Liquido Final": 90000},
            {"ID": "222222222", "Número Boleta": "", "Correo Enviado": "", "Liquido Final": 50000},
            {"ID": "333333333", "Número Boleta": "", "Correo Enviado": "❌ Error", "Liquido Final": 1},
            {"ID": "111111111", "Número Boleta": "99", "Correo Enviado": "❌ Error", "Liquido Final": 1},
        ]
    )
    out = estados_pago_por_fila(_solicitud(), pagos)

    assert set(out) == {1, 2}
    assert out[1][0] == PAGADO_AVISADO
    assert "Líquido pagado $90.000" in out[1][1]
    assert out[2] == (PAGADO_SIN_AVISO, "Líquido pagado $50.000 · correo de pago pendiente")


def test_estados_pago_aviso_con_error_y_sin_hoja():
    pagos = pd.DataFrame([{"ID": "111111111", "Número Boleta": "45", "Correo Enviado": "❌ Error de envío"}])
    assert estados_pago_por_fila(_solicitud(), pagos)[0][0] == PAGADO_AVISO_ERROR
    assert estados_pago_por_fila(_solicitud(), None) == {}


def test_excel_avance_agrega_discard_code(monkeypatch):
    import period_ops.avance as avance

    filas = {"rows": [{"observacion_descartes": "Monto distinto"}, {"observacion_descartes": ""}]}
    monkeypatch.setattr(avance, "_excel_avance", lambda *_a, **_k: filas)

    out = avance.excel_avance(2026, "Diciembre")
    assert [r["discard_code"] for r in out["rows"]] == ["monto_distinto", None]
