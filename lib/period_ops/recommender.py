"""Siguiente acción recomendada según el estado del período."""
from __future__ import annotations

from typing import Any



def recommend_next_action(
    stages: list[dict[str, Any]],
    *,
    kpis: dict[str, Any],
    running_job: dict[str, Any] | None = None,
    outbox_stats: dict[str, int] | None = None,
    period_status: str | None = None,
) -> dict[str, Any]:
    """Sugerencia del siguiente paso operativo (misma lógica que la UI)."""
    outbox_stats = outbox_stats or {}
    try:
        import period_policy

        if period_policy.is_closed_status(period_status):
            return {
                "kind": "review",
                "stage_num": None,
                "title": "Período cerrado",
                "message": (
                    "Este período está cerrado en la base de datos. "
                    "La API no permite jobs ni sesiones interactivas. "
                    "Selecciona un mes abierto o usa la consola con supervisión manual."
                ),
                "action_label": "Cambiar período",
            }
    except Exception:
        pass

    sorted_stages = sorted(stages, key=lambda s: int(s["stage_num"]))

    if running_job:
        sn = int(running_job.get("stage_num", -1))
        return {
            "kind": "wait",
            "stage_num": sn,
            "title": "Job en ejecución",
            "message": f"Espera a que termine el paso {sn} (job {running_job.get('id', '')}).",
            "action_label": "Ver seguimiento",
        }

    pending_outbox = int(outbox_stats.get("pending", 0))
    if pending_outbox > 0:
        return {
            "kind": "outbox",
            "stage_num": None,
            "title": "Correos pendientes en outbox",
            "message": f"Hay {pending_outbox} envío(s) pending. Revisa pestaña Avanzado → Outbox o ejecuta dispatch COM.",
            "action_label": "Ir a Avanzado",
        }

    failed = next(
        (s for s in sorted_stages if s.get("ui_status") == "ERROR" and s.get("enabled_for_api")),
        None,
    )
    if failed:
        sn = int(failed["stage_num"])
        return _recommend_run(
            failed,
            title=f"Reintentar paso {sn}",
            message=f"La última ejecución del paso {sn} falló. Revisa logs y vuelve a ejecutar.",
        )

    if int(kpis.get("total_rows") or 0) == 0:
        step0 = next((s for s in sorted_stages if s.get("stage_num") == 0), None)
        if step0 and step0.get("ui_status") != "OK":
            return _recommend_run(
                step0,
                title="Generar Solicitud",
                message="Aún no hay solicitudes en este período. Empieza por el paso 0.",
            )

    blocked = next((s for s in sorted_stages if s.get("ui_status") == "BLOCKED"), None)
    if blocked:
        sn = int(blocked["stage_num"])
        prereq = blocked.get("prerequisites") or {}
        msg = prereq.get("message") or "Completa los requisitos del checklist."
        return {
            "kind": "fix",
            "stage_num": sn,
            "title": f"Desbloquear paso {sn}",
            "message": msg,
            "action_label": f"Ver paso {sn}",
        }

    def _is_ready_stage(s: dict[str, Any]) -> bool:
        return s.get("ui_status") in {"READY", "PENDING"} and s.get("enabled_for_api")

    ready = next((s for s in sorted_stages if _is_ready_stage(s)), None)
    if ready and int(ready.get("stage_num", -1)) == 0 and int(kpis.get("total_rows") or 0) > 0:
        ready = next(
            (s for s in sorted_stages if _is_ready_stage(s) and int(s["stage_num"]) > 0),
            None,
        )

    no_recibidos = int(kpis.get("no_recibidos") or 0)
    stage3 = next((s for s in sorted_stages if int(s.get("stage_num", -1)) == 3), None)
    stage3_ok = bool(stage3 and stage3.get("ui_status") == "OK")
    trabajo_pendiente = next(
        (
            s
            for s in sorted_stages
            if s.get("ui_status") == "PENDING"
            and s.get("enabled_for_api")
            and "Faltan" in str(s.get("status_detail") or "")
            and "boleta" not in str(s.get("status_detail") or "").lower()
        ),
        None,
    )
    if trabajo_pendiente:
        sn = int(trabajo_pendiente["stage_num"])
        return _recommend_run(
            trabajo_pendiente,
            title=f"Pendiente: paso {sn}",
            message=str(trabajo_pendiente.get("status_detail") or "Este paso todavía tiene trabajo pendiente."),
        )

    def _reminders_recommendation() -> dict[str, Any]:
        return {
            "kind": "reminders",
            "stage_num": 1,
            "title": "Recordatorios a pendientes",
            "message": (
                f"Hay {no_recibidos} fila(s) NO RECIBIDO. "
                "Vuelve al paso 1 en modo solo recordatorios (no reenvía solicitudes originales)."
            ),
            "action_label": "Paso 1 · solo recordatorios",
            "params": {"reminders_only": True},
        }

    # Tras validar (paso 3 OK), si ya no hay trabajo de recepción 2–5 pendiente
    # y aún faltan boletas → priorizar recordatorios antes de pasos ≥6 o “completo”.
    faltan_boletas = int(kpis.get("faltan_boletas") or 0)
    plazo_abierto = bool(kpis.get("plazo_recepcion_abierto"))
    recordatorios_pendientes = int(kpis.get("recordatorios_pendientes") or 0)
    if faltan_boletas > 0 and plazo_abierto and int(kpis.get("correo_recepcion_pendiente") or 0) == 0:
        if bool(kpis.get("plazo_recordatorio_cumplido")) and recordatorios_pendientes > 0:
            return _reminders_recommendation()
        return {
            "kind": "wait",
            "stage_num": 2,
            "title": "Esperar boletas",
            "message": (
                f"Faltan {faltan_boletas} boleta(s) y el plazo de recepción sigue abierto. "
                "Cuando llegue correo nuevo, vuelve a bajar boletas. "
                "El informe espera a que cierre la recepción."
            ),
            "action_label": "Ver paso 2",
        }

    if no_recibidos > 0 and stage3_ok:
        inbound_ready = (
            ready is not None and int(ready.get("stage_num", -1)) in (2, 3, 4, 5)
        )
        if not inbound_ready:
            if plazo_abierto and not bool(kpis.get("plazo_recordatorio_cumplido")):
                pass
            elif recordatorios_pendientes == 0 and "recordatorios_pendientes" in kpis:
                pass
            else:
                return _reminders_recommendation()

    if ready:
        sn = int(ready["stage_num"])
        if sn >= 6 and faltan_boletas > 0 and plazo_abierto:
            return {
                "kind": "wait",
                "stage_num": 2,
                "title": "Esperar boletas",
                "message": (
                    f"Faltan {faltan_boletas} boleta(s). El informe del paso 6 espera "
                    "a que cierre el plazo de recepción."
                ),
                "action_label": "Ver paso 2",
            }
        stage1 = next((s for s in sorted_stages if int(s.get("stage_num", -1)) == 1), None)
        stage1_ok = bool(stage1 and stage1.get("ui_status") == "OK")
        xml_count = int(kpis.get("xml_files_in_month") or 0)
        if sn == 2 and stage1_ok and xml_count == 0:
            return _recommend_run(
                ready,
                title="Cuando lleguen boletas: paso 2",
                message=(
                    "Las solicitudes ya se enviaron. Cuando empiecen a llegar boletas por correo, "
                    "ejecuta el paso 2. Por defecto usa todo el mes; no acotes fechas de más "
                    "(si llega algo fuera del rango, no se baja)."
                ),
            )
        hint = _stage_run_hint(ready, kpis)
        return _recommend_run(
            ready,
            title=f"Paso {sn}",
            message=hint,
        )

    api_stages = [s for s in sorted_stages if s.get("enabled_for_api")]

    def _effectively_complete(s: dict[str, Any]) -> bool:
        if int(s["stage_num"]) == 0 and int(kpis.get("total_rows") or 0) > 0:
            return s.get("ui_status") in ("OK", "READY")
        return s.get("ui_status") == "OK"

    if api_stages and all(_effectively_complete(s) for s in api_stages):
        if no_recibidos > 0 and stage3_ok:
            return _reminders_recommendation()
        return {
            "kind": "complete",
            "stage_num": 10,
            "title": "Pipeline API al día",
            "message": "Todos los pasos 0–10 muestran última ejecución OK. Revisa carpeta/revisión o consola si falta algo manual.",
            "action_label": "Ver paso 10",
        }

    if no_recibidos > 0 and stage3_ok:
        return _reminders_recommendation()

    return {
        "kind": "review",
        "stage_num": 0,
        "title": "Revisar estado",
        "message": "Revisa el listado de pasos en la barra lateral.",
        "action_label": "Ver paso 0",
    }


def _recommend_run(stage: dict[str, Any], *, title: str, message: str) -> dict[str, Any]:
    sn = int(stage["stage_num"])
    extra = ""
    if stage.get("is_email_stage"):
        extra = " En pasos de correo, marca «Enviar correos reales» solo si corresponde."
    return {
        "kind": "run",
        "stage_num": sn,
        "title": title,
        "message": message + extra,
        "action_label": f"Ir a paso {sn}",
    }


def _stage_run_hint(stage: dict[str, Any], kpis: dict[str, Any]) -> str:
    sn = int(stage["stage_num"])
    desc = str(stage.get("description", ""))
    if sn == 2:
        xml = int(kpis.get("xml_files_in_month") or 0)
        if xml == 0:
            return (
                "Bajar boletas desde Outlook. Deja el rango del mes completo salvo que sepas "
                "que debes ampliarlo."
            )
        return f"Extraer boletas del correo ({desc}). Hay {xml} XML en carpeta."
    if sn == 3:
        rec = int(kpis.get("recibidos", 0))
        xml = int(kpis.get("xml_files_in_month", 0))
        return f"Validar recepción ({desc}). Hay {xml} XML y {rec} fila(s) con boleta ya revisada."
    if sn == 4:
        return f"Volcar datos XML al Excel ({desc})."
    if sn in (5, 7):
        return f"{desc}. Sin envío real solo previsualiza/analiza."
    if sn == 8:
        return f"{desc}. Usa map_ip_cft.csv en la carpeta del mes (generar con herramienta)."
    return desc or f"Ejecutar paso {sn}."
