"""Archivos generados por etapa o por job, restringidos a las raíces permitidas."""
from __future__ import annotations

import glob
import os
from typing import Any

import config
import stage_commands
from period_ops._comun import month_dir


def _safe_under_roots(path: str) -> bool:
    path = os.path.abspath(path)
    roots = [os.path.abspath(config.RAIZ), os.path.abspath(os.path.join(config.RAIZ, ".state"))]
    return any(path == r or path.startswith(r + os.sep) for r in roots)


def discover_period_artifacts(stage_num: int, year: int | str, month: str) -> list[dict[str, Any]]:
    """Artefactos conocidos en disco para un período/paso."""
    month_path = month_dir(year, month)
    found: list[dict[str, Any]] = []

    def add(aid: str, label: str, path: str, kind: str) -> None:
        if path and os.path.isfile(path) and _safe_under_roots(path):
            found.append(
                {
                    "id": aid,
                    "label": label,
                    "path": path,
                    "filename": os.path.basename(path),
                    "kind": kind,
                    "exists": True,
                    "size_bytes": os.path.getsize(path),
                }
            )

    solicitud = os.path.join(month_path, "Solicitud.xlsx")
    add("solicitud", "Solicitud.xlsx", solicitud, "xlsx")
    revision = os.path.join(month_path, "revision_carpetas.xlsx")
    add("revision_carpetas", "revision_carpetas.xlsx", revision, "xlsx")

    agrupa_dir = os.path.join(month_path, "logs_agrupa")
    if os.path.isdir(agrupa_dir):
        csvs = sorted(glob.glob(os.path.join(agrupa_dir, "resumen_agrupa_*.csv")))
        if csvs:
            add("resumen_agrupa", "Resumen agrupación (último CSV)", csvs[-1], "csv")

    return found


def artifacts_for_job(job: dict[str, Any]) -> list[dict[str, Any]]:
    """Artefactos descargables asociados a un job."""
    artifacts: list[dict[str, Any]] = []
    job_id = job.get("id", "")

    def add(aid: str, label: str, path: str, kind: str) -> None:
        if not path or not os.path.isfile(path):
            return
        if not _safe_under_roots(path):
            return
        artifacts.append(
            {
                "id": aid,
                "label": label,
                "path": path,
                "filename": os.path.basename(path),
                "kind": kind,
                "exists": True,
                "size_bytes": os.path.getsize(path),
                "download_url": f"/operations/jobs/{job_id}/artifacts/{aid}",
            }
        )

    log_path = job.get("log_path")
    add("job_log", f"Log del job ({job_id})", log_path, "log")

    stage_num = int(job.get("stage_num", 0))
    year = job.get("year")
    month = job.get("month")
    params = job.get("params") or {}

    primary = job.get("output_path")
    if not primary and year and month:
        primary = stage_commands.primary_output_for_stage(stage_num, year, month, params)
    if primary:
        add("primary", os.path.basename(primary), primary, "xlsx")

    if year and month:
        for art in discover_period_artifacts(stage_num, year, month):
            if art["id"] == "primary" and any(a["id"] == "primary" for a in artifacts):
                continue
            if art["id"] not in {a["id"] for a in artifacts}:
                art = dict(art)
                art["download_url"] = f"/operations/jobs/{job_id}/artifacts/{art['id']}"
                artifacts.append(art)

    return artifacts


def resolve_job_artifact_path(job: dict[str, Any], artifact_id: str) -> str | None:
    for art in artifacts_for_job(job):
        if art["id"] == artifact_id and art.get("exists"):
            return art["path"]
    return None
