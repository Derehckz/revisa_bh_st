"""Routers de la API: errores de dominio, cuerpos tipados, actualización parcial y parámetros de jobs."""
from __future__ import annotations

import os
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from api import errors, services
from api.app import app

_HEADERS = {"x-api-key": "test-key", "x-request-id": "pytest-routers"}


@pytest.fixture(scope="module")
def client() -> TestClient:
    os.environ["BH_API_KEY"] = "test-key"
    os.environ["BH_API_RATE_LIMIT_ENABLED"] = "0"
    return TestClient(app)


def test_arranque_cierra_corridas_y_sincroniza_periodos(monkeypatch):
    from db import pipeline_repository

    llamadas = []
    monkeypatch.setattr(pipeline_repository, "cerrar_corridas_colgadas", lambda: llamadas.append("corridas") or 0)
    monkeypatch.setattr(services, "sincronizar_periodos_desde_disco", lambda: llamadas.append("periodos"))
    with TestClient(app) as local:
        assert local.get("/health").json()["started_at"]
    assert llamadas == ["corridas", "periodos"]


def test_error_de_dominio_usa_el_mismo_formato_que_http_exception(client, monkeypatch):
    def no_existe(*_a, **_k):
        raise errors.NotFound("Período Abril 2026 no existe")

    monkeypatch.setattr("api.services.get_period_summary", no_existe)
    resp = client.get("/period/2026/Abril", headers=_HEADERS)
    assert resp.status_code == 404
    assert resp.json() == {
        "code": "HTTP_ERROR",
        "message": "Período Abril 2026 no existe",
        "details": {"request_id": "pytest-routers"},
    }


def test_error_de_dominio_con_detalle_estructurado_se_conserva(client, monkeypatch):
    def invalido(*_a, **_k):
        raise errors.Invalid(
            {"code": "VALIDATION_ERROR", "message": "q corto", "details": {"field": "q"}}
        )

    monkeypatch.setattr("api.services.search_period_boletas", invalido)
    resp = client.get("/period/2026/Abril/search/boletas?q=ab", headers=_HEADERS)
    assert resp.status_code == 422
    body = resp.json()
    assert body["code"] == "VALIDATION_ERROR"
    assert body["details"] == {"field": "q", "request_id": "pytest-routers"}


def test_cierre_valida_el_cuerpo(client, monkeypatch):
    llamadas = []
    monkeypatch.setattr(
        "api.operations.close_period",
        lambda year, month, operator=None, force=False: llamadas.append((year, month, force)) or {"ok": True},
    )
    assert client.post("/operations/period/close", headers=_HEADERS, json={"month": "Abril"}).status_code == 422
    resp = client.post(
        "/operations/period/close", headers=_HEADERS, json={"year": 2026, "month": " Abril ", "force": "false"}
    )
    assert resp.status_code == 200
    assert llamadas == [(2026, "Abril", False)]


def test_consistencia_y_reinicio_aceptan_cuerpo_vacio(client, monkeypatch):
    monkeypatch.setattr("api.maintenance.db_consistency_check", lambda limit=20: {"ok": True, "limit": limit})
    monkeypatch.setattr("api.maintenance.server_restart", lambda port=8000: {"ok": True, "port": port})
    assert client.post("/operations/db/consistency-check", headers=_HEADERS).json()["limit"] == 20
    assert client.post("/operations/server/restart", headers=_HEADERS).json()["port"] == 8000
    assert client.post("/operations/server/restart", headers=_HEADERS, json={"port": 8100}).json()["port"] == 8100


def test_inicio_de_etapa_conserva_confirmacion_de_sobrescritura(client, monkeypatch):
    recibido = {}
    monkeypatch.setattr(
        "api.operations.start_stage_job", lambda stage_num, payload: recibido.update(payload) or {"id": "x"}
    )
    resp = client.post(
        "/operations/stages/0/start",
        headers=_HEADERS,
        json={"year": 2026, "month": "Abril", "confirm_overwrite_sent": True},
    )
    assert resp.status_code == 200
    assert recibido["confirm_overwrite_sent"] is True


def test_inicio_de_etapa_traduce_errores(client, monkeypatch):
    from period_lock import PeriodLockError

    def bloqueado(*_a, **_k):
        raise PeriodLockError("período bloqueado")

    monkeypatch.setattr("api.operations.start_stage_job", bloqueado)
    resp = client.post("/operations/stages/3/start", headers=_HEADERS, json={"year": 2026, "month": "Abril"})
    assert resp.status_code == 409


def test_inbox_gaps_llega_al_detector(client, monkeypatch):
    monkeypatch.setattr(
        "period_ops.inbox_gaps_scan",
        lambda year, month, fecha_inicio=None, fecha_fin=None: {"year": year, "month": month, "gaps": []},
    )
    resp = client.get("/operations/period/inbox-gaps?year=2026&month=Abril", headers=_HEADERS)
    assert resp.status_code == 200
    assert resp.json()["gaps"] == []


class _SesionFalsa:
    def __init__(self, row):
        self._row = row
        self._consultas = 0

    def execute(self, _stmt):
        self._consultas += 1
        encontrado = self._row if self._consultas == 1 else None
        return SimpleNamespace(scalar_one_or_none=lambda: encontrado)

    def commit(self):
        pass

    def refresh(self, _row):
        pass


def test_update_docente_no_borra_los_campos_no_enviados(monkeypatch):
    import maestro_contacto

    row = SimpleNamespace(
        id=7,
        rut="11111111-1",
        nombre_completo="Docente",
        rut_sin_dv="11111111",
        email_personal="previo@dominio.cl",
        email_dp="dp@dominio.cl",
        telefono="+56900000000",
        direccion="Calle 1",
        sede="Sede A",
        activo="true",
    )
    monkeypatch.setattr(maestro_contacto, "ficha_error", lambda email, sede: None)
    monkeypatch.setattr(services, "_apply_dp_from_sede", lambda *_a: None)
    monkeypatch.setattr(services, "_sync_docente_excel", lambda *_a: None)
    monkeypatch.setattr(services, "_sync_open_solicitudes", lambda *_a: {})
    monkeypatch.setattr(services, "_docente_payload_with_stats", lambda *_a: {})

    services.update_docente(
        _SesionFalsa(row), 7, {"rut": row.rut, "nombre_completo": row.nombre_completo, "telefono": ""}
    )

    assert row.telefono is None
    assert row.email_personal == "previo@dominio.cl"
    assert row.sede == "Sede A"
    assert row.direccion == "Calle 1"
    assert row.activo == "true"


def _listado_vacio(year, month, estado, limit, offset) -> dict:
    return {
        "period": {"year": year, "month": month, "period_id": 1},
        "pagination": {"total": 0, "limit": limit, "offset": offset, "returned": 0},
        "filters": {"estado": estado},
        "data": [],
    }


def _capturar_listado(monkeypatch) -> dict:
    recibido: dict = {}

    def listar(_session, year, month, estado, limit, offset, **filtros):
        recibido.update(year=year, month=month, estado=estado, limit=limit, offset=offset, **filtros)
        return _listado_vacio(year, month, estado, limit, offset)

    monkeypatch.setattr(services, "list_period_boletas", listar)
    return recibido


def test_boletas_pasa_filtros_y_orden_al_servicio(client, monkeypatch):
    recibido = _capturar_listado(monkeypatch)
    resp = client.get(
        "/period/2026/Diciembre/boletas?estado=RECIBIDO&q=Perez&xml=con&monto_min=1000&monto_max=5000"
        "&sort=monto_bruto&dir=desc&limit=20&offset=40",
        headers=_HEADERS,
    )
    assert resp.status_code == 200
    assert recibido == {
        "year": 2026,
        "month": "Diciembre",
        "estado": "RECIBIDO",
        "limit": 20,
        "offset": 40,
        "q": "Perez",
        "xml": "con",
        "monto_min": 1000.0,
        "monto_max": 5000.0,
        "sort": "monto_bruto",
        "direction": "desc",
    }


def test_boletas_sin_filtros_mantiene_el_orden_por_id(client, monkeypatch):
    recibido = _capturar_listado(monkeypatch)
    assert client.get("/period/2026/Diciembre/boletas", headers=_HEADERS).status_code == 200
    assert {k: recibido[k] for k in ("estado", "limit", "offset", "q", "xml", "sort", "direction")} == {
        "estado": None,
        "limit": 50,
        "offset": 0,
        "q": None,
        "xml": None,
        "sort": "id",
        "direction": "asc",
    }


def test_boletas_rechaza_orden_desconocido(client):
    resp = client.get("/period/2026/Diciembre/boletas?sort=email", headers=_HEADERS)
    assert resp.status_code == 422


def test_historial_sin_rango_usa_el_anio_y_mes_actual(client, monkeypatch):
    from datetime import date

    from domain.periods import MESES

    from api import operations

    recibido = {}
    monkeypatch.setattr(operations, "list_execution_history", lambda **k: recibido.update(k) or {"data": []})
    assert client.get("/operations/history", headers=_HEADERS).status_code == 200
    hoy = date.today()
    assert recibido == {"year": hoy.year, "from_month": "Enero", "to_month": MESES[hoy.month - 1], "limit": 500}

    client.get("/operations/history?year=2025&from_month=Marzo&to_month=Abril", headers=_HEADERS)
    assert (recibido["year"], recibido["from_month"], recibido["to_month"]) == (2025, "Marzo", "Abril")
