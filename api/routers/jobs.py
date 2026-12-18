"""Jobs de etapas por subprocess e historial de ejecuciones."""
from __future__ import annotations

import os
from datetime import date
from typing import Annotated

from fastapi import APIRouter, HTTPException, Path, Query
from fastapi.responses import FileResponse

from api import operations
from api.routers._comun import CON_API_KEY, MEDIA_XLSX, JobId
from domain.periods import MESES

router = APIRouter(prefix="/operations", dependencies=CON_API_KEY)

_MEDIA_POR_EXTENSION = {".xlsx": MEDIA_XLSX, ".csv": "text/csv", ".log": "text/plain"}


def _rango_historial(year: int | None, from_month: str | None, to_month: str | None) -> dict:
    """Sin parámetros: desde enero hasta el mes actual del año en curso."""
    hoy = date.today()
    return {
        "year": year or hoy.year,
        "from_month": from_month or MESES[0],
        "to_month": to_month or MESES[hoy.month - 1],
    }


def _job_o_404(job_id: str) -> dict:
    job = operations.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail=f"Job {job_id} no encontrado")
    return job


@router.get("/history")
def operations_execution_history(
    year: int | None = Query(default=None, ge=2000, le=2100),
    from_month: str | None = Query(default=None),
    to_month: str | None = Query(default=None),
    limit: int = Query(default=500, ge=1, le=2000),
) -> dict:
    return operations.list_execution_history(**_rango_historial(year, from_month, to_month), limit=limit)


@router.get("/history/{entry_id}/logs")
def operations_history_logs(
    entry_id: Annotated[str, Path(min_length=4, max_length=128)],
    year: int | None = Query(default=None, ge=2000, le=2100),
    from_month: str | None = Query(default=None),
    to_month: str | None = Query(default=None),
    max_chars: int = Query(default=12000, ge=1000, le=50000),
) -> dict:
    return {
        "entry_id": entry_id,
        "logs": operations.read_history_logs(
            entry_id, **_rango_historial(year, from_month, to_month), max_chars=max_chars
        ),
    }


@router.get("/jobs")
def operations_jobs(
    limit: int = Query(default=20, ge=1, le=100),
    stage_num: int | None = Query(default=None, ge=0, le=10),
    year: int | None = Query(default=None, ge=2000, le=2100),
    month: str | None = Query(default=None),
) -> dict:
    return {"data": operations.list_jobs(limit=limit, stage_num=stage_num, year=year, month=month)}


@router.get("/jobs/{job_id}")
def operations_job_detail(job_id: JobId) -> dict:
    return _job_o_404(job_id)


@router.get("/jobs/{job_id}/logs")
def operations_job_logs(job_id: JobId, max_chars: int = Query(default=12000, ge=1000, le=50000)) -> dict:
    _job_o_404(job_id)
    return {"job_id": job_id, "logs": operations.read_job_log(job_id, max_chars=max_chars)}


@router.get("/jobs/{job_id}/log-file")
def operations_job_log_file(job_id: JobId):
    job = _job_o_404(job_id)
    log_path = job.get("log_path")
    if not log_path or not os.path.isfile(log_path):
        raise HTTPException(status_code=404, detail="Log no disponible")
    stage = job.get("stage_num", 0)
    return FileResponse(path=log_path, filename=f"stage{stage}_{job_id}.log", media_type="text/plain")


@router.get("/jobs/{job_id}/artifacts")
def operations_job_artifacts(job_id: JobId) -> dict:
    _job_o_404(job_id)
    return {"job_id": job_id, "artifacts": operations.get_job_artifacts(job_id)}


@router.get("/jobs/{job_id}/artifacts/{artifact_id}")
def operations_job_artifact_file(
    job_id: JobId,
    artifact_id: Annotated[str, Path(min_length=1, max_length=64, pattern=r"^[a-z0-9_]+$")],
):
    _job_o_404(job_id)
    path = operations.get_job_artifact_path(job_id, artifact_id)
    if not path:
        raise HTTPException(status_code=404, detail="Artefacto no disponible")
    media = _MEDIA_POR_EXTENSION.get(os.path.splitext(path)[1].lower(), "application/octet-stream")
    return FileResponse(path=path, filename=os.path.basename(path), media_type=media)


@router.get("/jobs/{job_id}/output")
def operations_job_output_file(job_id: JobId):
    """Legacy: descarga artefacto primary."""
    _job_o_404(job_id)
    output_path = operations.get_job_artifact_path(job_id, "primary") or operations.get_job_primary_output_path(job_id)
    if not output_path:
        raise HTTPException(status_code=404, detail="Archivo de salida no disponible")
    return FileResponse(path=output_path, filename=os.path.basename(output_path), media_type=MEDIA_XLSX)
