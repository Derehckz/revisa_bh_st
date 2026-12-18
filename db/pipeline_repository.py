"""Repositorio simple para registrar runs/etapas del pipeline en PostgreSQL."""
from __future__ import annotations

import logging

from datetime import datetime, timedelta, UTC
from typing import Optional

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from db.models import PipelineRun, PipelineStageRun
from db.period_label import etiqueta_periodo
from db.session import SessionLocal

_LOG = logging.getLogger(__name__)


def create_pipeline_run(
    run_id: str,
    period_label: Optional[str] = None,
    triggered_by: Optional[str] = None,
    mode: str = "INTERACTIVO",
) -> Optional[int]:
    try:
        with SessionLocal() as session:
            row = PipelineRun(
                run_id=run_id,
                period_label=period_label,
                triggered_by=triggered_by,
                mode=mode,
                status="RUNNING",
            )
            session.add(row)
            session.commit()
            session.refresh(row)
            return row.id
    except SQLAlchemyError:
        _LOG.exception("Error de base de datos en create_pipeline_run")
        return None


def finish_pipeline_run(run_db_id: int, status: str = "OK") -> bool:
    try:
        with SessionLocal() as session:
            row = session.get(PipelineRun, run_db_id)
            if row is None:
                return False
            row.status = status
            row.finished_at = datetime.now(UTC)
            session.commit()
            return True
    except SQLAlchemyError:
        _LOG.exception("Error de base de datos en finish_pipeline_run")
        return False


def create_stage_run(
    run_db_id: int,
    stage_num: int,
    stage_name: str,
    correlation_id: Optional[str] = None,
) -> Optional[int]:
    try:
        with SessionLocal() as session:
            row = PipelineStageRun(
                pipeline_run_id=run_db_id,
                stage_num=stage_num,
                stage_name=stage_name,
                correlation_id=correlation_id,
                status="RUNNING",
            )
            session.add(row)
            session.commit()
            session.refresh(row)
            return row.id
    except SQLAlchemyError:
        _LOG.exception("Error de base de datos en create_stage_run")
        return None


def finish_stage_run(
    stage_run_id: int,
    status: str = "OK",
    message: Optional[str] = None,
    *,
    rows_read: Optional[int] = None,
    rows_ok: Optional[int] = None,
    rows_error: Optional[int] = None,
) -> bool:
    try:
        with SessionLocal() as session:
            row = session.get(PipelineStageRun, stage_run_id)
            if row is None:
                return False
            row.status = status
            row.message = message
            row.finished_at = datetime.now(UTC)
            if rows_read is not None:
                row.rows_read = rows_read
            if rows_ok is not None:
                row.rows_ok = rows_ok
            if rows_error is not None:
                row.rows_error = rows_error
            session.commit()
            return True
    except SQLAlchemyError:
        _LOG.exception("Error de base de datos en finish_stage_run")
        return False


# El script del paso 0 registra su propia corrida; quien lo lanza no debe duplicarla.
STAGES_QUE_SE_REGISTRAN_SOLAS = frozenset({0})


def iniciar_ejecucion_paso(
    *,
    run_id: str,
    year,
    month,
    stage_num: int,
    stage_name: str,
    mode: str,
    triggered_by: Optional[str] = None,
) -> tuple[Optional[int], Optional[int]]:
    """Registra una ejecución suelta de un paso (web o job). Devuelve (run_db_id, stage_db_id)."""
    if int(stage_num) in STAGES_QUE_SE_REGISTRAN_SOLAS:
        return None, None
    run_db_id = create_pipeline_run(
        run_id=run_id[:64],
        period_label=etiqueta_periodo(year, month) or f"{year}-{month}",
        triggered_by=triggered_by,
        mode=mode,
    )
    if run_db_id is None:
        return None, None
    stage_db_id = create_stage_run(
        run_db_id=run_db_id,
        stage_num=int(stage_num),
        stage_name=stage_name[:128],
        correlation_id=run_id[:128],
    )
    return run_db_id, stage_db_id


def _numero(valor) -> Optional[int]:
    try:
        return int(valor)
    except (TypeError, ValueError):
        return None


def terminar_ejecucion_paso(
    run_db_id: Optional[int],
    stage_db_id: Optional[int],
    *,
    status: str,
    result: Optional[dict] = None,
) -> None:
    resultado = result if isinstance(result, dict) else {}
    stats = resultado.get("stats") if isinstance(resultado.get("stats"), dict) else resultado
    enviados = _numero(stats.get("sent"))
    fallidos = _numero(stats.get("failed"))
    filas = _numero(stats.get("rows")) or _numero(stats.get("total"))
    mensaje = resultado.get("error") or resultado.get("message")
    if stage_db_id is not None:
        finish_stage_run(
            stage_db_id,
            status=status,
            message=str(mensaje)[:2000] if mensaje else None,
            rows_read=filas,
            rows_ok=enviados,
            rows_error=fallidos,
        )
    if run_db_id is not None:
        finish_pipeline_run(run_db_id, status=status)


def cerrar_corridas_colgadas(*, modos_del_servidor: tuple[str, ...] = ("WEB", "JOB"), horas_cli: int = 24) -> int:
    """Marca INTERRUMPIDO las corridas que quedaron en RUNNING.

    Las del servidor (web/jobs) no pueden seguir vivas tras reiniciarlo; las de consola se
    cierran sólo si llevan más de ``horas_cli`` horas.
    """
    ahora = datetime.now(UTC)
    limite_cli = ahora - timedelta(hours=horas_cli)
    cerradas = 0
    try:
        with SessionLocal() as session:
            corridas = session.execute(
                select(PipelineRun).where(PipelineRun.status == "RUNNING")
            ).scalars()
            for run in corridas:
                del_servidor = run.mode in modos_del_servidor
                inicio = run.started_at
                if inicio is not None and inicio.tzinfo is None:
                    inicio = inicio.replace(tzinfo=UTC)
                vieja = inicio is not None and inicio < limite_cli
                if not (del_servidor or vieja):
                    continue
                run.status = "INTERRUMPIDO"
                run.finished_at = ahora
                for stage in run.stages:
                    if stage.status == "RUNNING":
                        stage.status = "INTERRUMPIDO"
                        stage.finished_at = ahora
                        stage.message = stage.message or "Proceso terminado sin cerrar la corrida"
                cerradas += 1
            session.commit()
    except SQLAlchemyError:
        _LOG.exception("Error de base de datos en cerrar_corridas_colgadas")
        return 0
    return cerradas
