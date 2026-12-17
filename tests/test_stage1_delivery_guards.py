"""Guardas del paso 1: plazos, dominio, vista previa y rebotes."""
from __future__ import annotations

import os
import sys

import pandas as pd

_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
_LIB = os.path.join(_REPO, "lib")
for p in (_LIB, _REPO):
    if p not in sys.path:
        sys.path.insert(0, p)

import email_templates as templates
import utils
from stages.stage1 import mail as mail_ops
from stages.stage1.service import _avisar_filas_duplicadas, _batch_preview_table


class _Ui:
    def __init__(self):
        self.tables = []
        self.logs = []

    def table(self, title, rows):
        self.tables.append((title, rows))

    def log(self, message, level="info"):
        self.logs.append(message)


def test_plazo_escrito_desde_selector_y_texto():
    import plazo_correo

    assert plazo_correo.plazo_escrito("2026-12-17", "19:00") == "17 Diciembre 2026 a las 19:00"
    assert plazo_correo.plazo_escrito("17  Diciembre 2026", "9:00") == "17 Diciembre 2026 a las 09:00"
    assert plazo_correo.plazo_escrito("fecha mala", "19:00") is None


def test_normalizar_espacios_colapsa_doble_espacio():
    assert utils.normalizar_espacios("17  Diciembre 2026") == "17 Diciembre 2026"


def test_plazo_del_correo_sin_doble_espacio():
    fecha, hora = templates.plazo_por_tipo(
        "original",
        fecha_limite_recepcion="17  Diciembre 2026",
        horario_recepcion="19:00",
    )
    assert fecha == "17 Diciembre 2026"
    assert hora == "19:00"
    cuerpo = templates.generar_cuerpo_solicitud(
        tipo="original",
        nombre_completo="Docente",
        rut_docente="1-9",
        rut_razon="65175242-6",
        razon_social="CFT",
        direccion_razon="Dir",
        glosa="Glosa",
        monto=1000,
        email_dp="",
        mes="DICIEMBRE",
        año=2026,
        fecha_limite_recepcion="17  Diciembre 2026",
        horario_recepcion="19:00",
    )
    assert "17  Diciembre" not in cuerpo
    assert "17 Diciembre 2026 a las 19:00" in cuerpo


def test_redactar_correo_oculta_casilla():
    assert utils.redactar_correo("persona@correo.cl") == "p***@correo.cl"
    assert "persona@" not in utils.redactar_correo("persona@correo.cl")


def test_dominio_inexistente_es_falso(monkeypatch):
    import socket

    def boom(domain, _port):
        raise socket.gaierror(socket.EAI_NONAME, "nodename nor servname provided")

    monkeypatch.setattr(socket, "getaddrinfo", boom)
    utils._DOMAIN_CACHE.clear()
    assert utils.dominio_correo_estado("a@dominio-que-no-existe.invalid") is False


def test_fila_con_dominio_inexistente_no_se_envia(monkeypatch):
    monkeypatch.setattr(utils, "dominio_correo_estado", lambda _email: False)
    df = pd.DataFrame(
        [{"EMPLID": "1-9", "NAME": "Docente", "Email_Docente": "a@no-existe.invalid"}]
    )
    invalidos = mail_ops.filas_sin_correo_valido(df, df.index)
    assert len(invalidos) == 1
    assert invalidos[0]["motivo"] == "dominio"


def test_preview_lista_todos_los_destinatarios():
    df = pd.DataFrame(
        [
            {"NAME": f"Docente {i}", "Email_Docente": f"d{i}@correo.cl", "CUS_TOT_HON": 1000}
            for i in range(45)
        ]
    )
    ui = _Ui()
    _batch_preview_table(ui, "correo original", 45, "Diciembre", "2026", df, df.index)
    dest = [rows for title, rows in ui.tables if title.startswith("Destinatarios")]
    assert dest and len(dest[0]) == 45
    assert ui.tables[-1][0] == "Destinatarios (45/45)"


def test_aviso_docente_con_dos_filas():
    df = pd.DataFrame(
        [
            {"Email_Docente": "mismo@correo.cl"},
            {"Email_Docente": "mismo@correo.cl"},
            {"Email_Docente": "otro@correo.cl"},
        ]
    )
    ui = _Ui()
    _avisar_filas_duplicadas(ui, df, df.index)
    assert any("1 docente" in msg and "correo propio" in msg for msg in ui.logs)


def test_rebote_desmarca_fila_y_limpia_idempotencia(monkeypatch):
    df = pd.DataFrame(
        [
            {
                "EMPLID": "1-9",
                "NAME": "Docente Uno",
                "MONTH": "Diciembre",
                "YEAR": 2026,
                "RUT RAZON": "65175242-6",
                "GLOSA": "Glosa",
                "Email_Docente": "rebote@correo.cl",
                "Correo Enviado": "✅ Enviado (original)",
            }
        ]
    )
    asunto = templates.generar_asunto_solicitud(
        "original", "DICIEMBRE", 2026, "1-9", "Docente Uno"
    )
    import outlook_mac

    monkeypatch.setattr(mail_ops.sys, "platform", "darwin")
    monkeypatch.setattr(
        outlook_mac,
        "list_delivery_failures",
        lambda: [{"subject": f"No se puede entregar: {asunto}", "body": "rebote@correo.cl"}],
    )
    cleared = []
    monkeypatch.setattr(mail_ops.mail_ledger, "clear_sent", lambda stage, key: cleared.append(key))
    ui = _Ui()
    assert mail_ops.reconciliar_rebotes(ui, df) == 1
    assert "Rebote" in str(df.at[0, "Correo Enviado"])
    assert cleared
    assert all("rebote@correo.cl" not in msg for msg in ui.logs)
