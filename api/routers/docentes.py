"""Docentes y directores de sede."""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Body, Path, Query

from api import schemas, services
from api.routers._comun import CON_API_KEY, OptMonth, OptYear, Operator, audit_safe
from db.session import SessionLocal

router = APIRouter(dependencies=CON_API_KEY)

DocenteId = Annotated[int, Path(ge=1)]
DirectorId = Annotated[int, Path(ge=1)]


@router.get("/docentes", response_model=schemas.DocenteListResponse)
def docentes(
    q: str | None = Query(default=None, min_length=2, max_length=100),
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0, le=100000),
) -> dict:
    with SessionLocal() as session:
        return services.list_docentes(session, q, limit, offset)


@router.get("/docentes/{docente_id}", response_model=schemas.DocenteProfileResponse)
def docente_profile(docente_id: DocenteId, limit: int = Query(default=200, ge=1, le=500)) -> dict:
    with SessionLocal() as session:
        return services.get_docente_profile(session, docente_id, limit)


@router.get("/docentes/{docente_id}/boletas", response_model=schemas.BoletaListResponse)
def docente_boletas(
    docente_id: DocenteId,
    year: OptYear = None,
    month: OptMonth = None,
    estado: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0, le=100000),
) -> dict:
    with SessionLocal() as session:
        return services.list_docente_boletas(session, docente_id, year, month, estado, limit, offset)


@router.get("/docentes/{docente_id}/metrics", response_model=schemas.DocenteMetricsResponse)
def docente_metrics(docente_id: DocenteId, year: OptYear = None, month: OptMonth = None) -> dict:
    with SessionLocal() as session:
        return services.get_docente_metrics(session, docente_id, year, month)


@router.get("/docentes/{docente_id}/emails", response_model=schemas.DocenteEmailsResponse)
def docente_emails(
    docente_id: DocenteId,
    tipo: str | None = Query(default=None, min_length=3, max_length=32),
    estado: str | None = Query(default=None, min_length=3, max_length=16),
    limit: int = Query(default=20, ge=1, le=200),
    offset: int = Query(default=0, ge=0, le=100000),
) -> dict:
    with SessionLocal() as session:
        return services.list_docente_emails(
            session, docente_id, tipo=tipo, estado=estado, limit=limit, offset=offset
        )


@router.post("/docentes", response_model=schemas.DocenteActionResponse)
def docente_create(operator: Operator, body: schemas.DocenteUpsertRequest = Body(...)) -> dict:
    with SessionLocal() as session:
        result = services.create_docente(session, body.model_dump())
    audit_safe(
        "docente.create",
        operator=operator,
        entity="docente",
        entity_id=str((result.get("docente") or {}).get("id") or ""),
        detail={"rut": body.rut},
    )
    return result


@router.put("/docentes/{docente_id}", response_model=schemas.DocenteActionResponse)
def docente_update(
    docente_id: DocenteId, operator: Operator, body: schemas.DocenteUpsertRequest = Body(...)
) -> dict:
    with SessionLocal() as session:
        result = services.update_docente(session, docente_id, body.model_dump(exclude_unset=True))
    audit_safe(
        "docente.update",
        operator=operator,
        entity="docente",
        entity_id=str(docente_id),
        detail={
            "email_personal": body.email_personal,
            "sede": body.sede,
            "email_dp": body.email_dp,
            "solicitud_actualizada": result.get("solicitud_actualizada") or [],
        },
    )
    return result


@router.post("/docentes/{docente_id}/disable", response_model=schemas.DocenteActionResponse)
def docente_disable(docente_id: DocenteId, operator: Operator) -> dict:
    with SessionLocal() as session:
        result = services.disable_docente(session, docente_id)
    audit_safe("docente.disable", operator=operator, entity="docente", entity_id=str(docente_id))
    return result


@router.delete("/docentes/{docente_id}", response_model=schemas.DocenteActionResponse)
def docente_delete(docente_id: DocenteId, operator: Operator) -> dict:
    with SessionLocal() as session:
        result = services.delete_docente(session, docente_id)
    audit_safe("docente.delete", operator=operator, entity="docente", entity_id=str(docente_id))
    return result


@router.get("/directores", response_model=schemas.DirectorListResponse)
def directores_list() -> dict:
    with SessionLocal() as session:
        return services.list_directores(session)


@router.post("/directores", response_model=schemas.DirectorActionResponse)
def director_create(operator: Operator, body: schemas.DirectorUpsertRequest = Body(...)) -> dict:
    with SessionLocal() as session:
        result = services.upsert_director(session, body.model_dump())
    audit_safe(
        "director.create",
        operator=operator,
        entity="director",
        entity_id=str((result.get("director") or {}).get("id") or ""),
        detail={"email": body.email, "sedes": body.sedes},
    )
    return result


@router.put("/directores/{director_id}", response_model=schemas.DirectorActionResponse)
def director_update(
    director_id: DirectorId, operator: Operator, body: schemas.DirectorUpsertRequest = Body(...)
) -> dict:
    with SessionLocal() as session:
        result = services.upsert_director(session, body.model_dump(), director_id=director_id)
    audit_safe(
        "director.update",
        operator=operator,
        entity="director",
        entity_id=str(director_id),
        detail={"email": body.email, "sedes": body.sedes},
    )
    return result


@router.delete("/directores/{director_id}")
def director_delete(director_id: DirectorId, operator: Operator) -> dict:
    with SessionLocal() as session:
        result = services.delete_director(session, director_id)
    audit_safe("director.delete", operator=operator, entity="director", entity_id=str(director_id))
    return result


@router.post("/directores/seed-from-excel", response_model=schemas.DirectorSeedResponse)
def directores_seed(operator: Operator) -> dict:
    with SessionLocal() as session:
        result = services.seed_directores(session)
    audit_safe("director.seed", operator=operator, entity="director", detail=result)
    return result
