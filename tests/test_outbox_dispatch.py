"""Reintento desde el outbox (pasos 1, 5 y 7) con Outlook simulado."""
from __future__ import annotations

import os

import email_outbox
import outbox_com_dispatch as dispatch
import pandas as pd
import pytest
from stages.stage1 import mail as mail1
from stages.stage5 import mail as mail5
from stages.stage7 import mail as mail7


@pytest.fixture()
def entorno(monkeypatch, bh_raiz_tmp):
    enviados: list[dict] = []

    def fake_send(_outlook, **kw):
        enviados.append(kw)
        return True

    monkeypatch.setattr("bh_outlook_mail.send_html_mail_with_backoff", fake_send)
    monkeypatch.setattr("stages.stage1.mail.conectar_outlook_app", lambda: object())
    monkeypatch.setattr("stages.stage5.service.conectar_outlook_app", lambda: object())
    monkeypatch.setattr("stages.stage7.service.conectar_outlook_app", lambda: object())
    monkeypatch.setattr("outlook_mac.wait_until_sent", lambda *a, **k: True)
    for mod in ("stages.stage1.mail", "stages.stage5.mail", "stages.stage7.mail"):
        monkeypatch.setattr(f"{mod}.time.sleep", lambda *_a: None)
    monkeypatch.setattr("stages.stage1.mail.email_repository.save_email_event", lambda **_k: None)
    monkeypatch.setattr("stages.stage5.mail.email_repository.save_email_event", lambda **_k: None)
    monkeypatch.setattr("stages.stage7.mail._registrar_envio_pago", lambda *a, **k: None)
    monkeypatch.setattr("stages.stage5.service.project_dataframe", lambda **_k: {})
    monkeypatch.setattr(
        "stages.stage7.payment_projection.project_pagos_dataframe", lambda **_k: {}
    )
    monkeypatch.setattr("period_snapshots.build_pagos_payload_from_df", lambda *a, **k: {})
    monkeypatch.setattr("period_snapshots.save_pagos_snapshot", lambda *a, **k: None)
    monkeypatch.setattr("stages.stage5.service.RAIZ", bh_raiz_tmp)
    monkeypatch.setattr("stages.stage7.service.RAIZ", bh_raiz_tmp)
    os.makedirs(os.path.join(bh_raiz_tmp, "2026", "Diciembre"), exist_ok=True)
    return bh_raiz_tmp, enviados


def _excel(raiz: str, hojas: dict[str, pd.DataFrame]) -> str:
    ruta = os.path.join(raiz, "2026", "Diciembre", "Solicitud.xlsx")
    with pd.ExcelWriter(ruta, engine="openpyxl") as w:
        for nombre, df in hojas.items():
            df.to_excel(w, sheet_name=nombre, index=False)
    return ruta


def _fila_solicitud(**extra):
    base = {
        "YEAR": 2026,
        "MONTH": "DICIEMBRE",
        "EMPLID": "11111111-1",
        "NAME": "Docente Uno",
        "Email_Docente": "uno@example.com",
        "RUT RAZON": "76111111-1",
        "NOMBRE RAZON": "Razon",
        "DireccionRazon": "Calle 1",
        "GLOSA": "Honorarios diciembre",
        "CUS_TOT_HON": 100000,
        "Correo Enviado": "",
        "Recordatorios Enviados": 0,
    }
    base.update(extra)
    return base


def test_paso1_reenvia_y_marca_outbox(entorno):
    raiz, enviados = entorno
    ruta = _excel(raiz, {"Sheet1": pd.DataFrame([_fila_solicitud()])})
    key = mail1.build_mail_item_key(
        2026, "DICIEMBRE", "11111111-1", "76111111-1", "uno@example.com", glosa="Honorarios diciembre"
    )
    ob_id = email_outbox.record_pending("script1.mail_send.original", key, {"tipo": "original"})

    ok, fail, skip = dispatch.dispatch_pending_com()

    assert (ok, fail, skip) == (1, 0, 0)
    assert email_outbox.get_row_status(ob_id) == "sent"
    assert len(enviados) == 1 and enviados[0]["to"] == "uno@example.com"
    df = pd.read_excel(ruta, sheet_name="Sheet1")
    assert "Enviado" in str(df.at[0, "Correo Enviado"])


def test_paso5_clave_con_fila_sin_boleta(entorno):
    raiz, enviados = entorno
    fila = _fila_solicitud(
        Estado_Recepcion="NO RECIBIDO",
        Observaciones="",
        Observacion_Descartes="",
        numeroBoleta_XML="",
        Correo_Recepcion_Enviado="",
    )
    ruta = _excel(raiz, {"Sheet1": pd.DataFrame([fila])})
    df = pd.read_excel(ruta, sheet_name=0)
    key = mail5.item_key_desde_fila(df.iloc[0], "2026", "Diciembre")
    assert key is not None and "row:" in key
    ob_id = email_outbox.record_pending(mail5.STAGE_ID, key, {"kind": "problema"})

    ok, fail, _skip = dispatch.dispatch_pending_com()

    assert (ok, fail) == (1, 0)
    assert email_outbox.get_row_status(ob_id) == "sent"
    assert len(enviados) == 1


def test_paso5_estado_cambiado_no_envia(entorno):
    raiz, enviados = entorno
    fila = _fila_solicitud(
        Estado_Recepcion="RECIBIDO",
        numeroBoleta_XML=55,
        Correo_Recepcion_Enviado="",
    )
    _excel(raiz, {"Sheet1": pd.DataFrame([fila])})
    key = mail5.build_item_key("2026", "Diciembre", "55", "uno@example.com", kind="problema")
    ob_id = email_outbox.record_pending(mail5.STAGE_ID, key, {"kind": "problema"})

    ok, fail, _skip = dispatch.dispatch_pending_com()

    assert (ok, fail) == (0, 1)
    assert email_outbox.get_row_status(ob_id) == "failed"
    assert enviados == []


def _fila_pago(**extra):
    base = {
        "MAIL": "uno@example.com",
        "Nombre": "Docente Uno",
        "ID": "11111111",
        "BANCO": "Banco",
        "FORMA PAGO": "CTA",
        "NªCUENTA": "123",
        "Número Boleta": 77,
        "Ubicación": "508",
        "LÍQUIDO": 91530,
        "Correo Enviado": "",
    }
    base.update(extra)
    return base


def test_paso7_reenvia_con_fecha_pago_del_payload(entorno):
    raiz, enviados = entorno
    ruta = _excel(
        raiz,
        {"Sheet1": pd.DataFrame([_fila_solicitud()]), "Pagos": pd.DataFrame([_fila_pago()])},
    )
    df = pd.read_excel(ruta, sheet_name="Pagos")
    key = mail7.item_key_desde_fila(df.iloc[0], "Diciembre 2026")
    ob_id = email_outbox.record_pending(mail7.STAGE_ID, key, {"fecha_pago": "20/12/2026"})

    ok, fail, _skip = dispatch.dispatch_pending_com()

    assert (ok, fail) == (1, 0)
    assert email_outbox.get_row_status(ob_id) == "sent"
    assert "20/12/2026" in enviados[0]["html_body"]


def test_paso7_sin_fecha_pago_falla(entorno):
    raiz, enviados = entorno
    _excel(raiz, {"Pagos": pd.DataFrame([_fila_pago()])})
    ob_id = email_outbox.record_pending(mail7.STAGE_ID, "x|" * 7 + "x", {})
    ok, fail, _skip = dispatch.dispatch_pending_com()
    assert (ok, fail) == (0, 1)
    assert email_outbox.get_row_status(ob_id) == "failed"
    assert enviados == []


def test_paso7_registra_fecha_pago_en_outbox(entorno):
    raiz, _enviados = entorno
    ruta = _excel(raiz, {"Pagos": pd.DataFrame([_fila_pago()])})
    df = pd.read_excel(ruta, sheet_name="Pagos")
    df["Correo Enviado"] = df["Correo Enviado"].fillna("").astype(object)
    from interaction.auto_adapter import AutoAdapter
    from interaction.types import SupervisionMode

    mail7.procesar_correos(
        AutoAdapter(allow_send=True, auto_accept_confirm=True, auto_accept_mail=True),
        df,
        mes_año_pago="Diciembre 2026",
        fecha_pago="20/12/2026",
        allow_send=True,
        force_resend=True,
        supervision_mode=SupervisionMode.BATCH,
        outlook=object(),
        ruta_excel=ruta,
    )
    filas = email_outbox.list_rows(stage_prefix=mail7.STAGE_ID)
    assert filas and '"fecha_pago": "20/12/2026"' in filas[0]["payload"]


def test_parse_script5_partes():
    assert dispatch._parse_script5_parts("2026|diciembre|55|a@b.cl|ok") == (
        "2026",
        "diciembre",
        "55",
        "a@b.cl",
        "ok",
    )
    assert dispatch._parse_script5_parts("2026|diciembre|row:1-9|2-7|a@b.cl|problema")[2] == "row:1-9|2-7"
    assert dispatch._parse_script5_parts("2026|diciembre|55|a@b.cl")[4] is None
