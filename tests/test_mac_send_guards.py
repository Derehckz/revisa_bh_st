"""Guardas de envío y revisión en el paso a macOS."""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

import bh_outlook_mail
import outlook_mac


def _load(name: str, rel: str):
    path = Path(__file__).resolve().parents[1] / rel
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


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
    informe = _load("informe6", "etapas/6.-Informe_final_boletas.py")
    agrupa = _load("agrupa9", "etapas/9.-agrupa_por_docente.py")
    assert informe.obtener_ins(508.0) == "IPS"
    assert informe.obtener_nombre_sede("114.0") == "Matriz LL"
    assert agrupa.obtener_institucion("508.0") == "IP"
    assert agrupa.obtener_institucion(114) == "CFT"


def test_clave_despacho_pagos_usa_ubicacion_y_numero_boleta():
    from outbox_com_dispatch import _build_script7_item_key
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
    built = _build_script7_item_key(fila, "Diciembre", "2026", mail7)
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
