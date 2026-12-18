"""Mantenimiento: base de datos, verificación y backfill de períodos, servidor y cola de correos."""
from __future__ import annotations

from fastapi import APIRouter, Body, Query

from api import maintenance, outbox_ops, schemas
from api.routers._comun import CON_API_KEY, Operator, errores_http

router = APIRouter(prefix="/operations", dependencies=CON_API_KEY)


@router.post("/period/backfill")
def operations_period_backfill(body: schemas.BackfillRequest = Body(...)) -> dict:
    """Sincroniza uno o todos los meses de un año (Excel → DB + snapshots)."""
    with errores_http(
        (FileNotFoundError, 404), (ValueError, 422), fallback=(503, "No se pudo hacer backfill")
    ):
        return maintenance.backfill_periods(
            year=body.year,
            month=(body.month or "").strip() or None,
            run_migrations=body.run_migrations,
        )


@router.post("/period/verify")
def operations_period_verify(body: schemas.PeriodVerifyRequest = Body(...)) -> dict:
    """Verifica período completo desde la web (migración + import + proyección + comparación)."""
    with errores_http(
        (FileNotFoundError, 404), (ValueError, 422), fallback=(503, "No se pudo verificar período")
    ):
        month = body.month.strip()
        if not month:
            raise ValueError("Parámetros year/month inválidos.")
        return maintenance.period_verify(
            body.year,
            month,
            run_migrations=body.run_migrations,
            run_consistency=body.run_consistency,
            consistency_limit=body.consistency_limit,
        )


@router.post("/db/migrate")
def operations_db_migrate() -> dict:
    """Aplica migraciones Alembic pendientes."""
    with errores_http((FileNotFoundError, 404), fallback=(503, "No se pudo migrar la base de datos")):
        return maintenance.db_migrate()


@router.post("/db/consistency-check")
def operations_db_consistency_check(
    body: schemas.ConsistencyCheckRequest | None = Body(default=None),
) -> dict:
    """Chequeo global de integridad del dominio."""
    limit = (body or schemas.ConsistencyCheckRequest()).limit
    with errores_http((ValueError, 422), fallback=(503, "No se pudo revisar consistencia")):
        return maintenance.db_consistency_check(limit=limit)


@router.post("/db/backup")
def operations_db_backup(operator: Operator) -> dict:
    with errores_http((RuntimeError, 503), fallback=(503, "No se pudo crear backup")):
        return maintenance.create_db_backup(operator=operator)


@router.get("/db/backups")
def operations_db_backups_list() -> dict:
    return maintenance.list_db_backups()


@router.post("/server/restart")
def operations_server_restart(body: schemas.ServerRestartRequest | None = Body(default=None)) -> dict:
    """Reinicia el servidor BH (solo Windows, misma máquina)."""
    port = (body or schemas.ServerRestartRequest()).port
    with errores_http(
        (RuntimeError, 501), (FileNotFoundError, 404), fallback=(503, "No se pudo reiniciar el servidor")
    ):
        return maintenance.server_restart(port=port)


@router.get("/outbox/stats")
def operations_outbox_stats() -> dict:
    return outbox_ops.outbox_stats()


@router.get("/outbox/rows")
def operations_outbox_rows(
    status: str | None = Query(default=None, max_length=32),
    limit: int = Query(default=50, ge=1, le=200),
) -> dict:
    return {"data": outbox_ops.outbox_list_rows(status=status, limit=limit)}


@router.post("/outbox/dispatch-com")
def operations_outbox_dispatch(
    limit: int = Query(default=30, ge=1, le=200),
    dry_run: bool = Query(default=False),
) -> dict:
    return outbox_ops.outbox_dispatch_com(limit=limit, dry_run=dry_run)


@router.post("/outbox/reopen-failed")
def operations_outbox_reopen(limit: int = Query(default=200, ge=1, le=500)) -> dict:
    return outbox_ops.outbox_reopen_failed(limit=limit)
