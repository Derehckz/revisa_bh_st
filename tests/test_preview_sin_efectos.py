"""La vista previa no escribe; las etapas 3 y 4 escriben solo tras guardar el Excel."""
from __future__ import annotations

import os
from unittest.mock import MagicMock

import pandas as pd
from interaction.auto_adapter import AutoAdapter
from stages.context import Stage4Context, Stage5Context, Stage7Context
from stages.stage1 import mail as mail1


def _ui(send: bool = False) -> AutoAdapter:
    return AutoAdapter(allow_send=send, auto_accept_confirm=True, auto_accept_mail=True)


def _mes(raiz: str) -> str:
    ruta = os.path.join(raiz, "2026", "Diciembre")
    os.makedirs(ruta, exist_ok=True)
    return ruta


def test_paso5_modo_prueba_no_toca_bitacora_ni_base(monkeypatch, bh_raiz_tmp):
    from stages.stage5.service import Stage5Service

    ruta = _mes(bh_raiz_tmp)
    df = pd.DataFrame(
        [
            {
                "Estado_Recepcion": "RECIBIDO CON ERROR",
                "Email_Docente": "uno@example.com",
                "NAME": "Uno",
                "numeroBoleta_XML": 5,
                "Correo_Recepcion_Enviado": "✅ Enviado (confirmación)",
                "Observaciones": "Monto distinto",
            }
        ]
    )
    df.to_excel(os.path.join(ruta, "Solicitud.xlsx"), index=False)
    monkeypatch.setattr("stages.stage5.service.RAIZ", bh_raiz_tmp)
    proyectar = MagicMock()
    monkeypatch.setattr("stages.stage5.service.project_dataframe", proyectar)
    limpiar = MagicMock()
    monkeypatch.setattr("mail_ledger.clear_sent", limpiar)

    ctx = Stage5Context(year="2026", month="Diciembre", allow_send=False, supervised=True)
    out = Stage5Service().run(ctx, _ui())

    assert out["ok"] is True
    proyectar.assert_not_called()
    limpiar.assert_not_called()


def test_paso7_sin_envio_no_proyecta_pagos(monkeypatch, bh_raiz_tmp):
    from stages.stage7.service import Stage7Service

    ruta = _mes(bh_raiz_tmp)
    with pd.ExcelWriter(os.path.join(ruta, "Solicitud.xlsx"), engine="openpyxl") as w:
        pd.DataFrame([{"A": 1}]).to_excel(w, sheet_name="Sheet1", index=False)
        pd.DataFrame(
            [{"MAIL": "uno@example.com", "Nombre": "Uno", "ID": "1", "LÍQUIDO": 100, "Correo Enviado": ""}]
        ).to_excel(w, sheet_name="Pagos", index=False)
    monkeypatch.setattr("stages.stage7.service.RAIZ", bh_raiz_tmp)
    proyectar = MagicMock()
    snapshot = MagicMock()
    monkeypatch.setattr("stages.stage7.payment_projection.project_pagos_dataframe", proyectar)
    monkeypatch.setattr("period_snapshots.save_pagos_snapshot", snapshot)

    ctx = Stage7Context(
        year="2026", month="Diciembre", fecha_pago="20/12/2026", allow_send=False, streamlined=True
    )
    out = Stage7Service().run(ctx, _ui())

    assert out["ok"] is True
    proyectar.assert_not_called()
    snapshot.assert_not_called()


def test_paso4_no_escribe_en_base_si_no_se_guarda_el_excel(monkeypatch, bh_raiz_tmp):
    from stages.stage4.service import Stage4Service

    ruta = _mes(bh_raiz_tmp)
    pd.DataFrame(
        [{"EMPLID": "1", "Estado_Recepcion": "RECIBIDO", "archivo_xml": "bhe_1.xml", "CUS_TOT_HON": 100}]
    ).to_excel(os.path.join(ruta, "Solicitud.xlsx"), index=False)
    with open(os.path.join(ruta, "bhe_1.xml"), "w", encoding="utf-8") as fh:
        fh.write("<x/>")
    monkeypatch.setattr("stages.stage4.service.RAIZ", bh_raiz_tmp)
    monkeypatch.setattr("stages.stage4.service.file_repository.get_or_create_periodo", lambda **_k: 1)
    monkeypatch.setattr(
        "stages.stage4.extraction_core.extraer_datos_completos_xml",
        lambda _p: {"totalHonorarios": "100", "rutReceptor": "1", "dvReceptor": "9"},
    )
    upsert = MagicMock()
    monkeypatch.setattr("stages.stage4.extraction_core.xml_repository.upsert_boleta_xml_data", upsert)
    proyectar = MagicMock()
    monkeypatch.setattr("stages.stage4.service.project_dataframe", proyectar)
    monkeypatch.setattr("stages.stage4.service.core.guardar_excel", lambda *a, **k: False)

    ctx = Stage4Context(year="2026", month="Diciembre", supervised=True, streamlined=True)
    out = Stage4Service().run(ctx, _ui())

    assert out["excel_saved"] is False
    upsert.assert_not_called()
    proyectar.assert_not_called()


def _df_pendiente():
    return pd.DataFrame(
        [
            {
                "EMPLID": "1-9",
                "NAME": "Uno",
                "MONTH": "DICIEMBRE",
                "YEAR": 2026,
                "RUT RAZON": "65175242-6",
                "GLOSA": "Glosa",
                "Email_Docente": "uno@example.com",
                "Correo Enviado": "⏳ Pendiente de confirmar en Outlook (original)",
                "Recordatorios Enviados": 0,
            }
        ]
    )


class _Ui:
    def log(self, *_a, **_k):
        pass


def test_paso1_pendiente_no_encontrado_queda_reintentable(monkeypatch):
    import outlook_mac

    df = _df_pendiente()
    monkeypatch.setattr(mail1.sys, "platform", "darwin")
    monkeypatch.setattr(outlook_mac, "sent_message_status", lambda *a, **k: "missing")
    limpiadas = []
    monkeypatch.setattr(mail1.mail_ledger, "clear_sent", lambda st, key: limpiadas.append(key))

    assert mail1.reconciliar_pendientes_confirmacion(_Ui(), df) == 1
    assert "pendiente de confirmar" not in str(df.at[0, "Correo Enviado"]).lower()
    assert limpiadas


def test_paso1_pendiente_confirmado_fija_idempotencia(monkeypatch):
    import outlook_mac

    df = _df_pendiente()
    monkeypatch.setattr(mail1.sys, "platform", "darwin")
    monkeypatch.setattr(outlook_mac, "sent_message_status", lambda *a, **k: "ready")
    marcadas = []
    monkeypatch.setattr(mail1.mail_ledger, "mark_sent", lambda st, key, **k: marcadas.append(key))

    assert mail1.reconciliar_pendientes_confirmacion(_Ui(), df) == 1
    assert df.at[0, "Correo Enviado"] == "✅ Enviado (original)"
    assert marcadas


def test_paso1_envio_sin_confirmar_no_marca_exito(monkeypatch, bh_raiz_tmp):
    df = _df_pendiente()
    df["Correo Enviado"] = ""
    df["NOMBRE RAZON"] = "Razon"
    df["DireccionRazon"] = "Calle"
    df["CUS_TOT_HON"] = 1000
    monkeypatch.setattr(mail1, "conectar_outlook_app", lambda: object())
    monkeypatch.setattr(mail1.bh_outlook_mail, "send_html_mail_with_backoff", lambda *a, **k: True)
    monkeypatch.setattr(mail1.sys, "platform", "darwin")
    monkeypatch.setattr("outlook_mac.wait_until_sent", lambda *a, **k: False)
    monkeypatch.setattr(mail1.time, "sleep", lambda *_a: None)
    monkeypatch.setattr(mail1.utils, "dominio_correo_estado", lambda _e: True)
    marcadas = []
    monkeypatch.setattr(mail1.mail_ledger, "mark_sent", lambda st, key, **k: marcadas.append(key))

    stats = mail1.enviar_correos(_ui(True), df, [0], force_resend=True)

    assert stats["unconfirmed"] == 1
    assert marcadas == []
