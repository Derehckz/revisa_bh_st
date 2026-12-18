"""Estado de cada etapa para la UI y vista general del período."""
from __future__ import annotations

import os
from typing import Any

import ops_execution_history
import stage_commands
from period_ops._comun import classify_mail_flag, month_dir
from period_ops.checklist import estimated_outputs_for_stage, prerequisite_checklist, prerequisites_summary, warnings_for_stage
from period_ops.pasos_boletas import avance_pasos_boletas, plazo_recordatorio_cumplido, recordatorios_pendientes
from period_ops.recommender import recommend_next_action
from period_ops.summary import period_summary


def _last_job_for_stage(jobs: list[dict[str, Any]], stage_num: int) -> dict[str, Any] | None:
    filtered = [j for j in jobs if j.get("stage_num") == stage_num]
    if not filtered:
        return None
    filtered.sort(key=lambda j: j.get("created_at", ""), reverse=True)
    return filtered[0]


def _status_from_last_execution(last: dict[str, Any] | None) -> str | None:
    if not last:
        return None
    st = str(last.get("status", "")).lower()
    if st == "running":
        return "RUNNING"
    if st == "failed":
        return "ERROR"
    if st == "success":
        return "OK"
    # Jobs API antiguos sin status; un log de disco "unknown" no cuenta como paso hecho.
    if st == "unknown" and str(last.get("source") or "") == "api":
        return "OK"
    return None


def _stage1_envio_completo(year: int | str, month: str) -> bool:
    """El paso 1 solo está cerrado si cada fila quedó enviada y confirmada."""
    path = os.path.join(month_dir(year, month), "Solicitud.xlsx")
    if not os.path.isfile(path):
        return False
    try:
        import pandas as pd

        df = pd.read_excel(path, sheet_name=0, engine="openpyxl")
    except Exception:
        return False
    if "Correo Enviado" not in df.columns or df.empty:
        return False
    for raw in df["Correo Enviado"]:
        clase = classify_mail_flag(raw)
        if clase != "enviado":
            return False
    return True


def _solicitud_has_resumen_boletas(year: int | str, month: str) -> bool:
    """True si Solicitud.xlsx ya tiene la hoja del informe (paso 6)."""
    path = os.path.join(month_dir(year, month), "Solicitud.xlsx")
    if not os.path.isfile(path):
        return False
    try:
        from openpyxl import load_workbook

        wb = load_workbook(path, read_only=True, data_only=False)
        names = {str(n).strip().lower() for n in wb.sheetnames}
        wb.close()
        return "resumen boletas" in names
    except Exception:
        return False


def _estado_pendiente_boletas(stage_num: int, year: int | str, month: str, base: str) -> tuple[str, str]:
    """OK solo si el paso cerró su trabajo; si faltan boletas, queda Pendiente."""
    if stage_num not in {2, 3, 4, 5} or base == "RUNNING":
        return base, ""
    info = avance_pasos_boletas(year, month)
    iniciado = {
        2: info["paso2"] or base == "OK",
        3: info["paso3"] or base == "OK",
        4: info["paso4"] or base == "OK",
        5: info["paso5"] or base == "OK",
    }[stage_num]
    if not iniciado:
        return base, ""
    if stage_num == 4 and info["paso3"] and info["extraccion_pendiente"] > 0:
        return "PENDING", f"Faltan {info['extraccion_pendiente']} extracción(es) XML."
    if stage_num == 5 and info["paso3"] and info["correo_recepcion_pendiente"] > 0:
        return "PENDING", f"Faltan {info['correo_recepcion_pendiente']} correo(s) de recepción."
    if info["faltan"] > 0 and info["plazo_abierto"]:
        if stage_num == 5 and info["correo_recepcion_pendiente"] == 0:
            return "PENDING", f"Correos al día. Faltan {info['faltan']} boleta(s)."
        return "PENDING", f"Faltan {info['faltan']} boleta(s). El plazo de recepción sigue abierto."
    if base == "ERROR" and stage_num == 5 and info["paso5"]:
        return "PENDING", "El último envío quedó a medias."
    if base == "ERROR":
        return "ERROR", ""
    return "OK", ""


def ui_status_for_stage(
    stage_num: int,
    year: int | str,
    month: str,
    *,
    jobs: list[dict[str, Any]] | None = None,
    running_job: dict[str, Any] | None = None,
    last_execution: dict[str, Any] | None = None,
) -> str:
    status, _detail = ui_status_detail_for_stage(
        stage_num,
        year,
        month,
        jobs=jobs,
        running_job=running_job,
        last_execution=last_execution,
    )
    return status


def ui_status_detail_for_stage(
    stage_num: int,
    year: int | str,
    month: str,
    *,
    jobs: list[dict[str, Any]] | None = None,
    running_job: dict[str, Any] | None = None,
    last_execution: dict[str, Any] | None = None,
) -> tuple[str, str]:
    if running_job and running_job.get("stage_num") == stage_num:
        return "RUNNING", ""
    last = last_execution
    if not last:
        job = _last_job_for_stage(jobs or [], stage_num)
        if job:
            last = ops_execution_history._api_job_summary(job)
    from_last = _status_from_last_execution(last)
    if stage_num == 1 and from_last == "OK" and not _stage1_envio_completo(year, month):
        return "ERROR", ""
    if from_last:
        return _estado_pendiente_boletas(stage_num, year, month, from_last)
    if stage_num == 0:
        solicitud = os.path.join(month_dir(year, month), "Solicitud.xlsx")
        if os.path.isfile(solicitud):
            return "OK", ""
    # Paso 6 no escribe log histórico por defecto; la hoja Resumen Boletas es la evidencia.
    if stage_num == 6 and _solicitud_has_resumen_boletas(year, month):
        return "OK", ""
    inferred, detail = _estado_pendiente_boletas(stage_num, year, month, "READY")
    if inferred in {"OK", "PENDING"}:
        return inferred, detail
    checklist = prerequisite_checklist(stage_num, year, month)
    if not prerequisites_summary(checklist)["ok"]:
        return "BLOCKED", ""
    return "READY", ""


def period_overview(
    year: int,
    month: str,
    *,
    jobs: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    jobs = jobs or []
    period_jobs = [
        j
        for j in jobs
        if str(j.get("year")) == str(year) and str(j.get("month")) == month
    ]
    running = next((j for j in period_jobs if j.get("status") == "running"), None)
    history_by_stage = ops_execution_history.last_executions_by_stage(
        year, month, api_jobs=jobs
    )

    stages_out: list[dict[str, Any]] = []
    for meta in stage_commands.list_stages_metadata():
        sn = meta["stage_num"]
        checklist = prerequisite_checklist(sn, year, month)
        prereq = prerequisites_summary(checklist)
        last = history_by_stage.get(sn)
        ui_status, status_detail = ui_status_detail_for_stage(
            sn,
            year,
            month,
            jobs=period_jobs,
            running_job=running,
            last_execution=last,
        )
        stages_out.append(
            {
                **meta,
                "ui_status": ui_status,
                "status_detail": status_detail,
                "prerequisites": prereq,
                "checklist": checklist,
                "warnings": warnings_for_stage(sn, year, month),
                "estimated_outputs": estimated_outputs_for_stage(sn, year, month),
                "last_job": last,
            }
        )

    try:
        import email_outbox

        outbox_stats = email_outbox.stats_by_status()
    except Exception:
        outbox_stats = {}

    kpis = period_summary(year, month)
    try:
        avance_pasos = avance_pasos_boletas(year, month)
        kpis = dict(kpis)
        kpis["faltan_boletas"] = int(avance_pasos.get("faltan") or 0)
        kpis["plazo_recepcion_abierto"] = bool(avance_pasos.get("plazo_abierto"))
        kpis["correo_recepcion_pendiente"] = int(avance_pasos.get("correo_recepcion_pendiente") or 0)
        kpis["plazo_recordatorio_cumplido"] = plazo_recordatorio_cumplido(year, month)
        kpis["recordatorios_pendientes"] = recordatorios_pendientes(year, month)
    except Exception:
        pass
    period_status = None
    try:
        import period_policy

        period_status = period_policy.get_period_status(year, month)
    except Exception:
        period_status = None

    try:
        import sync_status

        sync_status_out = sync_status.period_sync_status(year, month)
    except Exception as exc:
        sync_status_out = {"status": "unknown", "message": f"No se pudo evaluar sync_status: {exc}", "details": {}}

    return {
        "period": {"year": year, "month": month, "status": period_status or "abierto"},
        "kpis": kpis,
        "stages": stages_out,
        "running_job": (
            {"id": running["id"], "stage_num": running.get("stage_num"), "type": running.get("type")}
            if running
            else None
        ),
        "outbox_stats": outbox_stats,
        "sync_status": sync_status_out,
        "recommendation": recommend_next_action(
            stages_out,
            kpis=kpis,
            running_job=running,
            outbox_stats=outbox_stats,
            period_status=period_status,
        ),
    }
