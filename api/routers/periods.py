"""Períodos: listado, resumen, correos, XML, corridas y estadísticas del año."""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Path, Query

from api import schemas, services
from api.routers._comun import CON_API_KEY, PathMonth, PathYear
from db.session import SessionLocal

router = APIRouter(dependencies=CON_API_KEY)


@router.get("/periods", response_model=list[schemas.PeriodItem])
def list_periods() -> list[dict]:
    with SessionLocal() as session:
        return services.list_periods(session)


@router.post("/periods/sync", response_model=list[schemas.PeriodItem])
def sync_periods() -> list[dict]:
    """Registra en la base los meses que tienen carpeta en disco y devuelve la lista."""
    services.sincronizar_periodos_desde_disco()
    with SessionLocal() as session:
        return services.list_periods(session)


@router.get("/period/{year}/{month}", response_model=schemas.PeriodSummaryResponse)
def period_summary(year: PathYear, month: PathMonth) -> dict:
    with SessionLocal() as session:
        return services.get_period_summary(session, year, month)


@router.get("/period/{year}/{month}/insights", response_model=schemas.PeriodInsightsResponse)
def period_insights(year: PathYear, month: PathMonth) -> dict:
    with SessionLocal() as session:
        return services.get_period_insights(session, year, month)


@router.get("/period/{year}/{month}/emails", response_model=schemas.PeriodEmailsResponse)
def period_emails(
    year: PathYear,
    month: PathMonth,
    estado: str | None = None,
    tipo: str | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0, le=100000),
) -> dict:
    with SessionLocal() as session:
        return services.list_period_emails(session, year, month, estado, tipo, limit, offset)


@router.get("/period/{year}/{month}/xml", response_model=schemas.PeriodXmlResponse)
def period_xml(
    year: PathYear,
    month: PathMonth,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0, le=100000),
) -> dict:
    with SessionLocal() as session:
        return services.list_period_xml(session, year, month, limit, offset)


@router.get("/runs", response_model=schemas.RunsResponse)
def list_runs(
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0, le=100000),
) -> dict:
    with SessionLocal() as session:
        return services.list_runs(session, limit, offset)


@router.get("/runs/{run_id}/stages", response_model=schemas.RunStagesResponse)
def run_stages(run_id: Annotated[str, Path(min_length=8, max_length=128)]) -> dict:
    with SessionLocal() as session:
        return services.get_run_stages(session, run_id)


@router.get("/stats/year/{year}", response_model=schemas.YearStatsResponse)
def year_stats(year: PathYear) -> dict:
    with SessionLocal() as session:
        return services.get_year_stats(session, year)
