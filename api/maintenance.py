"""Mantenimiento de la base y del servidor: migraciones, verificación, respaldos, reinicio."""
from __future__ import annotations

import os
from typing import Any

import config


def _month_path(year: int, month: str) -> str:
    return os.path.join(config.RAIZ, str(year), month)


def backfill_periods(
    *,
    year: int,
    month: str | None = None,
    run_migrations: bool = True,
) -> dict:
    """Importa Excel→DB + snapshots informe/pagos para uno o todos los meses del año."""
    import period_snapshots
    from db import db_maintenance

    migration = db_maintenance.run_alembic_upgrade() if run_migrations else None
    months: list[str] = []
    if month:
        months = [str(month).strip().capitalize()]
    else:
        year_dir = os.path.join(config.RAIZ, str(year))
        if os.path.isdir(year_dir):
            for name in sorted(os.listdir(year_dir)):
                sol = os.path.join(year_dir, name, "Solicitud.xlsx")
                if os.path.isfile(sol):
                    months.append(name)

    results: list[dict] = []
    for m in months:
        try:
            verify = period_verify(
                year,
                m,
                run_migrations=False,
                run_consistency=False,
            )
            snaps = verify.get("snapshots") or {}
            has_data = bool(
                (snaps.get("informe") or {}).get("ok")
                or (snaps.get("pagos") or {}).get("ok")
                or (verify.get("import_stats") or {}).get("boletas_upserted")
                or (verify.get("projection") or {}).get("projected")
            )
            # Compare Excel/DB puede tener diferencias sin impedir lectura histórica.
            results.append(
                {
                    "month": m,
                    "ok": bool(has_data or verify.get("ok")),
                    "aligned": bool(verify.get("ok")),
                    "verify": verify,
                }
            )
        except Exception as exc:
            # Aún intentar snapshots si el período existe
            try:
                snaps = period_snapshots.sync_snapshots_for_period(year, m, prefer_freeze=True)
                has_snap = bool(
                    (snaps.get("informe") or {}).get("ok")
                    or (snaps.get("pagos") or {}).get("ok")
                )
            except Exception as snap_exc:
                snaps = {"error": str(snap_exc)}
                has_snap = False
            results.append(
                {
                    "month": m,
                    "ok": has_snap,
                    "aligned": False,
                    "error": str(exc),
                    "snapshots": snaps,
                }
            )

    ok_count = sum(1 for r in results if r.get("ok"))
    return {
        "ok": ok_count == len(results) and len(results) > 0,
        "year": year,
        "months": months,
        "ok_count": ok_count,
        "total": len(results),
        "migration": migration,
        "results": results,
    }


def list_audit_events(*, year: int | None = None, month: str | None = None, limit: int = 100) -> dict:
    from db import audit

    return {"events": audit.list_events(year=year, month=month, limit=limit)}


def create_db_backup(*, operator: str | None = None) -> dict:
    from db import db_maintenance

    result = db_maintenance.create_postgres_backup()
    from db import audit

    audit.record_event(
        action="db.backup",
        operator=operator,
        entity="postgres",
        detail={"path": result.get("path"), "size_bytes": result.get("size_bytes")},
    )
    return result


def list_db_backups() -> dict:
    from db import db_maintenance

    return db_maintenance.list_postgres_backups()


def db_migrate() -> dict:
    """Aplica migraciones Alembic pendientes."""
    from db import db_maintenance

    return db_maintenance.run_alembic_upgrade()


def db_consistency_check(*, limit: int = 20) -> dict:
    """Chequeo global de integridad del dominio."""
    from db import db_maintenance

    return db_maintenance.consistency_check(limit=limit)


def server_restart(*, port: int = 8000) -> dict:
    """Reinicia el servidor BH (Windows, misma máquina)."""
    import server_restart as server_restart_mod

    return server_restart_mod.restart_server(port=port)


def period_verify(
    year: int,
    month: str,
    *,
    run_migrations: bool = True,
    run_consistency: bool = True,
    consistency_limit: int = 20,
) -> dict:
    """
    Verificación web de período:
    - migraciones DB (opcional)
    - sincroniza docentes y proyecta la Solicitud a la base (una sola proyección)
    - compara Excel vs DB
    - métricas del período y consistencia global (opcional)
    """
    from db import compare_excel_db
    from db import db_maintenance
    from db import import_excel_snapshot

    migration: dict[str, Any] | None = None
    if run_migrations:
        migration = db_maintenance.run_alembic_upgrade()

    month_dir = _month_path(year, month)
    solicitud = os.path.join(month_dir, "Solicitud.xlsx")
    if not os.path.isfile(solicitud):
        raise FileNotFoundError(f"No existe {solicitud}")

    sheet = import_excel_snapshot.detect_solicitud_sheet(solicitud)
    import_stats = import_excel_snapshot.run_import(
        path=solicitud,
        sheet_solicitud=sheet,
        sheet_resumen="Resumen Boletas",
        anio=year,
        mes_nombre=month,
    )
    projection = {
        "projected": import_stats.get("boletas_upserted", 0),
        "failed": import_stats.get("errores", 0),
    }
    dedupe = db_maintenance.dedupe_period_boletas(year=year, month=month)
    compare_stats = compare_excel_db.compare_period(year=year, month=month, sheet=sheet)
    period_stats = db_maintenance.period_check(year, month)
    consistency: dict[str, Any] | None = None
    if run_consistency:
        consistency = db_maintenance.consistency_check(limit=consistency_limit)

    aligned = compare_stats.get("differences", 0) == 0
    snapshots: dict[str, Any] | None = None
    try:
        import period_snapshots

        snapshots = period_snapshots.sync_snapshots_for_period(year, month, prefer_freeze=True)
    except Exception as exc:
        snapshots = {"ok": False, "error": str(exc)}

    return {
        "ok": aligned and (consistency is None or consistency.get("ok", True)),
        "year": year,
        "month": month,
        "solicitud": solicitud,
        "sheet": sheet,
        "migration": migration,
        "import_stats": import_stats,
        "projection": projection,
        "dedupe": dedupe,
        "compare": compare_stats,
        "period_check": period_stats,
        "consistency": consistency,
        "snapshots": snapshots,
    }
