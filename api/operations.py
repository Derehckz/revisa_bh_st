"""Operaciones del período para la API y orquestador de jobs de etapas (consola vía subprocess).

El registro de jobs vive en ``api.job_store``; mantenimiento en ``api.maintenance``;
la cola de correos en ``api.outbox_ops``.
"""
from __future__ import annotations

import os
import subprocess
import threading
import uuid
from datetime import UTC, datetime
from typing import Any

import config
import ops_execution_history
import stage_commands
import stage_interactive_options
import period_ops
import stage_ui_guides
from api import job_store, run_tracking
from period_lock import PeriodLock, PeriodLockError

_REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


class StageNotEnabledError(ValueError):
    """La etapa existe pero aún no está habilitada para arranque vía API."""


def _month_path(year: int, month: str) -> str:
    return os.path.join(config.RAIZ, str(year), month)


def list_stages() -> dict:
    job_store.ensure_loaded()
    return {"stages": stage_commands.list_stages_metadata()}


def list_stage_options(stage_num: int, year: int, month: str) -> dict:
    job_store.ensure_loaded()
    stage = stage_commands.get_stage(stage_num)
    if not stage:
        raise ValueError(f"Etapa inválida: {stage_num}")

    checklist = period_ops.prerequisite_checklist(stage_num, year, month)
    prereq = period_ops.prerequisites_summary(checklist)
    period_jobs = job_store.jobs_for_period(year, month)
    running = job_store.running_job_for_period(year, month, jobs=period_jobs)

    base: dict[str, Any] = {
        "stage_num": stage_num,
        "year": year,
        "month": month,
        "prerequisites": prereq,
        "checklist": checklist,
        "warnings": period_ops.warnings_for_stage(stage_num, year, month),
        "estimated_outputs": period_ops.estimated_outputs_for_stage(stage_num, year, month),
        "ui_status": period_ops.ui_status_for_stage(
            stage_num, year, month, jobs=period_jobs, running_job=running
        ),
        "enabled_for_api": stage_num in stage_commands.API_ENABLED_STAGES,
        "period_kpis": period_ops.period_summary(year, month),
        "running_job": (
            {"id": running["id"], "stage_num": running.get("stage_num")}
            if running
            else None
        ),
    }

    base["guide"] = stage_ui_guides.get_stage_guide(stage_num)
    base["choices"] = stage_interactive_options.build_interactive_choices(stage_num, year, month)

    if stage_num in stage_commands.EMAIL_STAGES or stage_num == 2:
        try:
            from outlook_utils import check_outlook_health

            base["outlook_health"] = check_outlook_health(probe_com=True)
        except Exception as e:
            base["outlook_health"] = {
                "ready": False,
                "process_running": False,
                "exe_found": False,
                "com_ok": None,
                "can_auto_launch": False,
                "message": f"No se pudo comprobar Outlook: {e}",
                "required_for_stages": [1, 2, 5, 7],
            }

    if stage_num == 0:
        opts = list_step0_options(year, month)
        base.update(opts)
        try:
            base["arrastre_preview"] = preview_step0_arrastre(int(year), str(month))
        except Exception as exc:
            base["arrastre_preview"] = {
                "year": int(year),
                "month": str(month).strip().capitalize(),
                "lookback": [],
                "previous_closed": False,
                "count": 0,
                "total_monto": 0,
                "rows": [],
                "message": f"No se pudo calcular el arrastre de provisionados: {exc}",
                "error": str(exc),
            }
    else:
        base["month_dir"] = _month_path(year, month)
        schema = stage_commands.params_schema_for_stage(stage_num)
        base["params_schema"] = stage_interactive_options.enrich_params_schema(
            stage_num, year, month, schema
        )
        base["is_email_stage"] = stage_num in stage_commands.EMAIL_STAGES

    return base


def period_overview(year: int, month: str) -> dict:
    job_store.ensure_loaded()
    jobs = job_store.jobs_for_period(year, month, limit=80)
    return period_ops.period_overview(year, month, jobs=jobs)


def excel_avance(year: int, month: str, *, row_limit: int = 500) -> dict:
    return period_ops.excel_avance(year, month, row_limit=row_limit)


def final_report(year: int, month: str) -> dict:
    import final_report as final_report_module

    return final_report_module.period_final_report(year, month)


def pagos_report(year: int, month: str) -> dict:
    import pagos_report as pagos_report_module

    return pagos_report_module.period_pagos_report(year, month)


def monthly_checklist(year: int, month: str) -> dict:
    import monthly_checklist as mc

    return mc.monthly_checklist(year, month)


def close_period(year: int, month: str, *, operator: str | None = None, force: bool = False) -> dict:
    import period_close

    return period_close.close_period(year, month, operator=operator, force=force)


def reopen_period(year: int, month: str, *, operator: str | None = None) -> dict:
    import period_close

    return period_close.reopen_period(year, month, operator=operator)


def mark_contabilidad(
    year: int,
    month: str,
    *,
    status: str,
    operator: str | None = None,
    notes: str | None = None,
) -> dict:
    import contabilidad_validation

    return contabilidad_validation.mark_contabilidad(
        year, month, status=status, operator=operator, notes=notes
    )


def inbox_gaps_scan(
    year: int, month: str, *, fecha_inicio: str | None = None, fecha_fin: str | None = None
) -> dict:
    return period_ops.inbox_gaps_scan(year, month, fecha_inicio=fecha_inicio, fecha_fin=fecha_fin)


def default_maestro_path(year: int, month: str, filename: str | None = None) -> str | None:
    """Ruta del maestro indicado, o del primer .xlsx del mes que no sea la Solicitud."""
    month_dir = _month_path(year, str(month).strip().capitalize())
    if filename:
        return os.path.join(month_dir, os.path.basename(filename))
    files = [
        f
        for f in (os.listdir(month_dir) if os.path.isdir(month_dir) else [])
        if f.lower().endswith(".xlsx") and f.casefold() != "solicitud.xlsx"
    ]
    return os.path.join(month_dir, files[0]) if files else None


def validate_maestro_file(path: str) -> dict:
    import maestro_validation

    return maestro_validation.validate_maestro_path(path)


def period_sync_status(year: int, month: str, *, refresh: bool = False) -> dict:
    """E5/E11: estado de sincronización Excel↔PostgreSQL, con refresco opcional."""
    if refresh:
        import sync_projector

        return sync_projector.apply_hints(year, month, {"ensure_periods_from_disk": True})
    import sync_status

    return sync_status.period_sync_status(year, month)


def export_period_snapshot_excel(year: int, month: str) -> tuple[str, bytes]:
    """Exporta Solicitud.xlsx detallada desde PostgreSQL."""
    import solicitud_export

    return solicitud_export.export_solicitud_excel(year, month)


def get_job_artifacts(job_id: str) -> list[dict]:
    job = get_job(job_id)
    if not job:
        return []
    return period_ops.artifacts_for_job(job)


def get_job_artifact_path(job_id: str, artifact_id: str) -> str | None:
    job = get_job(job_id)
    if not job:
        return None
    return period_ops.resolve_job_artifact_path(job, artifact_id)


def preview_step0_arrastre(year: int, month: str) -> dict:
    import arrastre_provisionados

    return arrastre_provisionados.preview_arrastre_provisionados(str(month), int(year))


def list_step0_options(year: int, month: str) -> dict:
    import period_bootstrap

    month_dir = _month_path(year, month)
    if not os.path.isdir(month_dir):
        return {
            "year": year,
            "month": month,
            "month_dir": month_dir,
            "maestro_files": [],
            "bd_candidates": [],
        }

    maestro_files = sorted(
        [
            f
            for f in os.listdir(month_dir)
            if f.lower().endswith(".xlsx")
            and os.path.isfile(os.path.join(month_dir, f))
            and not period_bootstrap._is_excluded_maestro_name(f)
        ]
    )
    root_files = sorted(
        [
            f
            for f in os.listdir(config.RAIZ)
            if f.lower().endswith(".xlsx") and os.path.isfile(os.path.join(config.RAIZ, f))
        ]
    )
    bd_candidates = [f for f in root_files if "bd" in f.lower() or "docentes" in f.lower()]
    return {
        "year": year,
        "month": month,
        "month_dir": month_dir,
        "maestro_files": maestro_files,
        "bd_candidates": bd_candidates,
    }


def _run_job(job_id: str, cmd: list[str], cwd: str, log_path: str, env: dict[str, str]) -> None:
    job = job_store.snapshot(job_id)
    corrida = run_tracking.iniciar_corrida(
        run_id=f"job-{job_id}",
        year=job.get("year"),
        month=job.get("month"),
        stage_num=job.get("stage_num", 0),
        mode="JOB",
        triggered_by=job.get("operator") or job.get("triggered_by"),
    )
    return_code = -1
    try:
        with open(log_path, "w", encoding="utf-8") as log_file:
            try:
                return_code = _run_job_body(job_id, cmd, cwd, log_file, env)
            except Exception as exc:
                log_file.write(f"\n[ERROR] {exc}\n")
                raise
            finally:
                _finish_job(job_id, return_code, corrida, log_file)
    finally:
        job_store.release_lock(job_id)


def _run_job_body(job_id: str, cmd: list[str], cwd: str, log_file, env: dict[str, str]) -> int:
    log_file.write(f"[{datetime.now(UTC).isoformat()}] START {' '.join(cmd)}\n")
    child_env = env.copy()
    child_env["PYTHONIOENCODING"] = "utf-8:replace"
    child_env["PYTHONUTF8"] = "1"
    child_env["RICH_DISABLE_LEGACY_WINDOWS"] = "1"
    child_env["TERM"] = "xterm-256color"
    process = subprocess.Popen(
        cmd,
        cwd=cwd,
        env=child_env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    job_store.update(job_id, pid=process.pid)
    if process.stdout is not None:
        for line in process.stdout:
            log_file.write(line)
            log_file.flush()
    return process.wait()


def _finish_job(job_id: str, return_code: int, corrida: tuple, log_file) -> None:
    """Cierra la corrida, revisa la base y marca el job; corre también si el job falló con excepción."""
    run_tracking.terminar_corrida(
        corrida,
        run_tracking.estado_de_codigo(return_code),
        None if return_code == 0 else {"error": f"returncode={return_code}"},
    )
    if return_code == 0:
        job = job_store.snapshot(job_id)
        for aviso in run_tracking.revisar_consistencia(job.get("year"), job.get("month")):
            log_file.write(f"[BD] {aviso}\n")
    finished = datetime.now(UTC).isoformat()
    job = job_store.update(
        job_id,
        status="success" if return_code == 0 else "failed",
        return_code=return_code,
        finished_at=finished,
    )
    if job:
        try:
            from db import audit

            audit.record_event(
                action=f"job.{job['status']}",
                operator=job.get("operator") or job.get("triggered_by"),
                period_year=int(job["year"]) if job.get("year") is not None else None,
                period_month=job.get("month"),
                entity="job",
                entity_id=job_id,
                detail={
                    "stage_num": job.get("stage_num"),
                    "return_code": return_code,
                    "type": job.get("type"),
                },
            )
        except Exception:
            pass
    log_file.write(f"\n[{finished}] END return_code={return_code}\n")


def _job_type(stage_num: int) -> str:
    stage = stage_commands.get_stage(stage_num)
    if not stage:
        return f"stage_{stage_num}"
    base = os.path.basename(stage["file"]).replace(".py", "")
    return f"stage{stage_num}_{base}"


def start_stage_job(stage_num: int, params: dict[str, Any]) -> dict:
    job_store.ensure_loaded()

    if stage_num not in stage_commands.API_ENABLED_STAGES:
        raise StageNotEnabledError(
            f"La etapa {stage_num} aún no está habilitada para ejecución desde la API. "
            f"Use la consola: python etapas/... o python main.py"
        )

    year = params.get("year")
    month = params.get("month")
    if year is None or not month:
        raise ValueError("params debe incluir year y month")

    operator = (params.pop("operator", None) or params.pop("triggered_by", None) or None)
    if isinstance(operator, str):
        operator = operator.strip() or None

    if stage_num == 0:
        maestro_name = str(params.get("maestro_file") or "").strip()
        if maestro_name:
            import config as _cfg
            import maestro_validation

            maestro_path = os.path.join(
                _cfg.RAIZ, str(year), str(month).strip().capitalize(), os.path.basename(maestro_name)
            )
            validation = maestro_validation.validate_maestro_path(maestro_path)
            if not validation.get("ok"):
                errs = "; ".join(validation.get("errors") or ["Maestro inválido"])
                raise ValueError(f"Maestro no válido: {errs}")

    stage_commands.check_prerequisites(stage_num, year, month)

    running = job_store.running_job_for_period(year, month)
    if running:
        raise ValueError(
            f"Ya hay un job en ejecución para {month} {year} "
            f"(id={running['id']}, paso {running.get('stage_num')}). Espere a que termine."
        )

    period_lock = PeriodLock(year, month, script=f"job-stage{stage_num}")
    try:
        period_lock.acquire()
    except PeriodLockError as exc:
        raise PeriodLockError(
            f"No se puede iniciar el job: período {month} {year} está bloqueado "
            f"por otra ejecución en curso ({exc})"
        ) from exc

    try:
        merged = dict(params)
        merged.setdefault("year", year)
        merged.setdefault("month", month)

        cmd = stage_commands.build_stage_command(
            _REPO_ROOT,
            stage_num,
            year=year,
            month=month,
            params=merged,
            api_mode=True,
        )

        jobs_dir = job_store.jobs_dir()
        job_id = uuid.uuid4().hex[:12]
        log_path = os.path.join(jobs_dir, f"{job_id}.log")

        env = os.environ.copy()
        env["BH_NON_INTERACTIVE"] = "1"
        env["BH_YEAR"] = str(year)
        env["BH_MONTH"] = str(month)

        job = {
            "id": job_id,
            "stage_num": stage_num,
            "type": _job_type(stage_num),
            "status": "running",
            "year": int(year) if str(year).isdigit() else year,
            "month": month,
            "params": {k: v for k, v in merged.items() if k not in ("ruta_bd", "operator", "triggered_by")},
            "cmd": cmd,
            "created_at": datetime.now(UTC).isoformat(),
            "log_path": log_path,
            "pid": None,
            "return_code": None,
            "finished_at": None,
            "operator": operator,
            "triggered_by": operator,
            # Campos legacy paso 0 (compatibilidad front)
            "maestro_file": merged.get("maestro_file", ""),
            "bd_file": merged.get("bd_file", ""),
            "output_file": merged.get("output_file") or "Solicitud.xlsx",
        }
        try:
            from db import audit

            audit.record_event(
                action="job.started",
                operator=operator,
                period_year=int(year) if str(year).isdigit() else None,
                period_month=str(month),
                entity="job",
                entity_id=job_id,
                detail={"stage_num": stage_num, "type": job["type"]},
            )
        except Exception:
            pass

        out_path = stage_commands.primary_output_for_stage(stage_num, year, month, merged)
        if out_path:
            job["output_path"] = out_path
            job["output_file"] = os.path.basename(out_path)
    except Exception:
        period_lock.release()
        raise

    job_store.store_lock(job_id, period_lock)

    job_store.add(job)

    worker = threading.Thread(
        target=_run_job,
        args=(job_id, cmd, _REPO_ROOT, log_path, env),
        daemon=True,
    )
    worker.start()
    return dict(job)


def start_step0_job(
    *,
    year: int,
    month: str,
    maestro_file: str,
    bd_file: str,
    output_file: str | None = None,
) -> dict:
    """Compatibilidad con POST /operations/step0/start."""
    params: dict[str, Any] = {
        "year": year,
        "month": month,
        "maestro_file": maestro_file,
        "bd_file": bd_file,
    }
    if output_file:
        params["output_file"] = output_file
    return start_stage_job(0, params)


def get_job(job_id: str) -> dict | None:
    return job_store.get(job_id)


def list_jobs(
    limit: int = 20,
    stage_num: int | None = None,
    year: int | str | None = None,
    month: str | None = None,
) -> list[dict]:
    return job_store.list_jobs(limit=limit, stage_num=stage_num, year=year, month=month)


def list_execution_history(
    *,
    year: int,
    from_month: str,
    to_month: str,
    limit: int = 500,
) -> dict:
    all_jobs = job_store.all_jobs()
    return ops_execution_history.list_execution_history(
        year=year,
        from_month=from_month,
        to_month=to_month,
        api_jobs=all_jobs,
        limit=limit,
    )


def read_history_logs(
    entry_id: str,
    *,
    year: int,
    from_month: str = "Enero",
    to_month: str = "Diciembre",
    max_chars: int = 50000,
) -> str:
    job = get_job(entry_id)
    if job:
        return read_job_log(entry_id, max_chars=max_chars)
    hist = list_execution_history(
        year=year,
        from_month=from_month,
        to_month=to_month,
        limit=2000,
    )
    entry = next((e for e in hist["data"] if e["id"] == entry_id), None)
    if entry and entry.get("artifact_path", "").lower().endswith(".xlsx"):
        return "(Archivo Excel — descárgalo desde Resultados del período o la carpeta del mes.)"
    return ops_execution_history.read_history_log(entry_id, hist["data"], max_chars=max_chars)


def read_job_log(job_id: str, max_chars: int = 12000) -> str:
    return job_store.read_log(job_id, max_chars=max_chars)


def get_job_primary_output_path(job_id: str) -> str | None:
    job = get_job(job_id)
    if not job:
        return None
    stage_num = job.get("stage_num", 0)
    year = job.get("year")
    month = job.get("month")
    if year is None or not month:
        return None
    path = stage_commands.primary_output_for_stage(
        stage_num,
        year,
        month,
        job.get("params") or {},
    )
    if path and os.path.isfile(path):
        return path
    stored = job.get("output_path")
    if stored and os.path.isfile(stored):
        return stored
    return None
