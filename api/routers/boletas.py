"""Boletas de un período: listado, búsqueda, detalle y archivos XML/PDF."""
from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Path, Query
from fastapi.responses import FileResponse

from api import schemas, services
from api.routers._comun import CON_API_KEY, PathMonth, PathYear
from db.session import SessionLocal

router = APIRouter(dependencies=CON_API_KEY)

BoletaId = Annotated[int, Path(ge=1)]


@router.get("/period/{year}/{month}/boletas", response_model=schemas.BoletaListResponse)
def period_boletas(
    year: PathYear,
    month: PathMonth,
    estado: str | None = None,
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0, le=100000),
    q: str | None = Query(default=None, max_length=100),
    xml: Literal["con", "sin"] | None = None,
    monto_min: float | None = Query(default=None, ge=0),
    monto_max: float | None = Query(default=None, ge=0),
    sort: Literal["id", "emplid", "docente_nombre", "estado_recepcion", "monto_bruto"] = "id",
    dir: Literal["asc", "desc"] = "asc",
) -> dict:
    with SessionLocal() as session:
        return services.list_period_boletas(
            session,
            year,
            month,
            estado,
            limit,
            offset,
            q=q,
            xml=xml,
            monto_min=monto_min,
            monto_max=monto_max,
            sort=sort,
            direction=dir,
        )


@router.get("/period/{year}/{month}/search/boletas", response_model=schemas.BoletaSearchResponse)
def search_period_boletas(
    year: PathYear,
    month: PathMonth,
    q: str = Query(..., min_length=2, max_length=100),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0, le=100000),
) -> dict:
    with SessionLocal() as session:
        return services.search_period_boletas(session, year, month, q, limit, offset)


@router.get("/period/{year}/{month}/boletas/{boleta_id}", response_model=schemas.BoletaDetailResponse)
def boleta_detail(year: PathYear, month: PathMonth, boleta_id: BoletaId) -> dict:
    with SessionLocal() as session:
        return services.get_boleta_detail(session, year, month, boleta_id)


@router.get("/period/{year}/{month}/boletas/{boleta_id}/files/{file_type}")
def boleta_file(
    year: PathYear,
    month: PathMonth,
    boleta_id: BoletaId,
    file_type: Annotated[str, Path(pattern=r"^(xml|pdf)$")],
):
    with SessionLocal() as session:
        full_path, base_name = services.get_boleta_file_path(session, year, month, boleta_id, file_type)
    media_type = "application/xml" if file_type == "xml" else "application/pdf"
    return FileResponse(path=full_path, filename=base_name, media_type=media_type)
