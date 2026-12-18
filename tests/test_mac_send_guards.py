"""Guardas de envío y revisión en el paso a macOS."""
from __future__ import annotations

from pathlib import Path

import bh_outlook_mail
import outlook_mac
import pytest

_REPO = Path(__file__).resolve().parents[1]




def test_connect_mac_exige_cuenta_visible(monkeypatch):
    monkeypatch.setattr(
        outlook_mac,
        "probe",
        lambda: {"ok": True, "accounts": 0, "inbox": 0, "user": "", "error": None},
    )
    with pytest.raises(RuntimeError, match="cuenta"):
        outlook_mac.connect()


def test_mac_no_reintenta_si_enviados_no_se_pueden_leer(monkeypatch):
    calls = {"n": 0}

    def boom(*_a, **_k):
        calls["n"] += 1
        raise RuntimeError("timeout después de enviar")

    monkeypatch.setattr(bh_outlook_mail.sys, "platform", "darwin")
    monkeypatch.setattr(bh_outlook_mail, "send_html_mail_once", boom)
    monkeypatch.setattr(bh_outlook_mail, "_mac_send_confirmed", lambda _s, _t: None)
    ok = bh_outlook_mail.send_html_mail_with_backoff(
        None, to="a@b.cl", subject="x", max_attempts=3, base_delay_s=0
    )
    assert ok is False
    assert calls["n"] == 1


def test_mac_no_reintenta_si_el_correo_ya_esta_en_enviados(monkeypatch):
    calls = {"n": 0}

    def boom(*_a, **_k):
        calls["n"] += 1
        raise RuntimeError("osascript devolvió error")

    monkeypatch.setattr(bh_outlook_mail.sys, "platform", "darwin")
    monkeypatch.setattr(bh_outlook_mail, "send_html_mail_once", boom)
    monkeypatch.setattr(bh_outlook_mail, "_mac_send_confirmed", lambda _s, _t: True)
    ok = bh_outlook_mail.send_html_mail_with_backoff(
        None, to="a@b.cl", subject="x", max_attempts=3, base_delay_s=0
    )
    assert ok is True
    assert calls["n"] == 1


def test_location_508_punto_cero():
    from stages.stage6 import core as informe
    from stages.stage9 import core as agrupa

    assert informe.obtener_ins(508.0) == "IPS"
    assert informe.obtener_nombre_sede("114.0") == "Matriz LL"
    assert agrupa.obtener_institucion("508.0") == "IP"
    assert agrupa.obtener_institucion(114) == "CFT"


def test_clave_despacho_pagos_usa_ubicacion_y_numero_boleta():
    from stages.stage7 import mail as mail7

    fila = {
        "MAIL": "docente@correo.cl",
        "ID": "11111111",
        "Ubicación": "508",
        "Número Boleta": "77",
        "FORMA PAGO": "CTA",
        "NªCUENTA": "123",
        "LÍQUIDO": 91530,
    }
    built = mail7.item_key_desde_fila(fila, "Diciembre 2026")
    expected = mail7.build_item_key(
        "Diciembre 2026",
        "11111111",
        "docente@correo.cl",
        "508",
        "77",
        "CTA",
        mail7.normalizar_nro_cuenta("123"),
        mail7.normalizar_monto_liquido(91530),
    )
    assert built == expected
