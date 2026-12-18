"""Eventos de auditoría."""
from __future__ import annotations

from fastapi import APIRouter, Query

from api import maintenance
from api.routers._comun import CON_API_KEY

router = APIRouter(dependencies=CON_API_KEY)


@router.get("/audit/events")
def audit_events_list(
    year: int | None = Query(default=None, ge=2000, le=2100),
    month: str | None = Query(default=None, min_length=3, max_length=20),
    limit: int = Query(default=100, ge=1, le=500),
) -> dict:
    return maintenance.list_audit_events(year=year, month=month, limit=limit)
