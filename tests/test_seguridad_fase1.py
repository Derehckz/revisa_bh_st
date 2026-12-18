"""Controles de seguridad de la fase 1: límite por IP, keys, ids y rutas locales."""
from __future__ import annotations

import pytest

from api import security


@pytest.fixture()
def rate_limit(monkeypatch):
    settings = {
        "BH_API_RATE_LIMIT_ENABLED": "1",
        "BH_API_RATE_LIMIT_MAX_REQUESTS": "2",
        "BH_API_RATE_LIMIT_WINDOW_SECONDS": "60",
    }
    monkeypatch.setattr(security, "get_setting", lambda k, d="": settings.get(k, d))
    monkeypatch.setattr(security, "_RATE_BUCKETS", type(security._RATE_BUCKETS)(security._RATE_BUCKETS.default_factory))
    return settings


def test_limite_por_ip_no_se_evade_rotando_keys(rate_limit):
    assert not security.check_rate_limit("10.0.0.1", "k1")["limited"]
    assert not security.check_rate_limit("10.0.0.1", "k2")["limited"]
    assert security.check_rate_limit("10.0.0.1", "k3")["limited"]
    assert not security.check_rate_limit("10.0.0.2", "k1")["limited"]


def test_buckets_vencidos_se_limpian(rate_limit, monkeypatch):
    monkeypatch.setattr(security, "_PRUNE_THRESHOLD", 1)
    reloj = iter([0.0, 0.0, 1000.0])
    monkeypatch.setattr(security.time, "monotonic", lambda: next(reloj))
    security.check_rate_limit("a")
    security.check_rate_limit("b")
    security.check_rate_limit("c")
    assert set(security._RATE_BUCKETS) == {"c"}


def test_key_se_compara_en_tiempo_constante():
    keys = {"clave-larga-1", "clave-larga-2"}
    assert security.key_valida("clave-larga-2", keys)
    assert not security.key_valida("clave-larga", keys)
    assert not security.key_valida("", keys)
    assert not security.key_valida(None, keys)


@pytest.mark.parametrize("value", ["abc123de0f01", "0123456789ab"])
def test_ids_validos(value):
    assert security.is_valid_id(value)


@pytest.mark.parametrize("value", ["", "../../etc", "ABC123DE0F01", "abc123de0f0", "abc123de0f011", None])
def test_ids_invalidos(value):
    assert not security.is_valid_id(value)


def test_job_id_invalido_es_422(monkeypatch):
    from fastapi.testclient import TestClient

    from api.app import app

    monkeypatch.setattr(security, "get_api_keys", lambda: {"test-key"})
    monkeypatch.setenv("BH_API_RATE_LIMIT_ENABLED", "0")
    client = TestClient(app)
    resp = client.get("/operations/jobs/..%2F..%2Fsecret", headers={"x-api-key": "test-key"})
    assert resp.status_code in (404, 422)
    resp = client.get("/operations/jobs/NOTHEX123456", headers={"x-api-key": "test-key"})
    assert resp.status_code == 422


def test_sesion_con_id_invalido_no_crea_carpetas(bh_raiz_tmp):
    import os

    from api.interactive import sessions

    assert sessions.get_session("../../fuera") is None
    with pytest.raises(KeyError):
        sessions._meta_path("../../fuera")
    assert not os.path.exists(os.path.join(bh_raiz_tmp, "fuera"))


@pytest.fixture()
def mes_dir(tmp_path, monkeypatch):
    import local_open

    monkeypatch.setattr(local_open.config, "RAIZ", str(tmp_path))
    mes = tmp_path / "2026" / "Diciembre"
    mes.mkdir(parents=True)
    return mes


def test_local_open_valida_mes_contra_catalogo(mes_dir):
    import local_open

    (mes_dir / "Solicitud.xlsx").write_bytes(b"PK")
    assert local_open.resolve_period_file(2026, "diciembre", name="Solicitud.xlsx").endswith("Solicitud.xlsx")
    with pytest.raises(ValueError):
        local_open.resolve_period_dir(2026, "..")
    with pytest.raises(ValueError):
        local_open.resolve_period_dir(2026, "Diciembre/../../..")


@pytest.mark.parametrize("name", ["script.sh", "app.command", "../Solicitud.xlsx", "sub/x.pdf", ".."])
def test_local_open_rechaza_extensiones_y_rutas(mes_dir, name):
    import local_open

    (mes_dir / "script.sh").write_text("echo")
    (mes_dir / "app.command").write_text("echo")
    with pytest.raises(ValueError):
        local_open.resolve_period_file(2026, "Diciembre", name=name)


def test_local_open_rechaza_symlink_fuera_del_mes(mes_dir, tmp_path):
    import local_open

    afuera = tmp_path / "secreto.xlsx"
    afuera.write_bytes(b"PK")
    (mes_dir / "enlace.xlsx").symlink_to(afuera)
    with pytest.raises(ValueError):
        local_open.resolve_period_file(2026, "Diciembre", name="enlace.xlsx")


@pytest.mark.parametrize("ext", [".xlsx", ".pdf", ".xml", ".json", ".txt", ".log"])
def test_local_open_extensiones_permitidas(mes_dir, ext):
    import local_open

    (mes_dir / f"archivo{ext}").write_bytes(b"x")
    assert local_open.resolve_period_file(2026, "Diciembre", name=f"archivo{ext}")
