"""Ejecuta etapas en hilo de fondo con adaptador web."""
from __future__ import annotations

import os
import sys

_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
_LIB = os.path.join(_REPO, "lib")
for p in (_LIB, _REPO):
    if p not in sys.path:
        sys.path.insert(0, p)

from interaction.exceptions import SessionCancelled  # noqa: E402
from interaction.recording_adapter import RecordingAdapter  # noqa: E402
from interaction.web_adapter import WebAdapter  # noqa: E402
from api import run_tracking  # noqa: E402
from api.interactive import sessions  # noqa: E402


_SERVICIOS = {
    0: ("Stage0Context", "stages.stage0.service", "Stage0Service"),
    1: ("Stage1Context", "stages.stage1.service", "Stage1Service"),
    2: ("Stage2Context", "stages.stage2.service", "Stage2Service"),
    3: ("Stage3Context", "stages.stage3.service", "Stage3Service"),
    4: ("Stage4Context", "stages.stage4.service", "Stage4Service"),
    5: ("Stage5Context", "stages.stage5.service", "Stage5Service"),
    6: ("Stage6Context", "stages.stage6.service", "Stage6Service"),
    7: ("Stage7Context", "stages.stage7.service", "Stage7Service"),
    8: ("Stage8Context", "stages.stage8.service", "Stage8Service"),
    9: ("Stage9Context", "stages.stage9.service", "Stage9Service"),
    10: ("Stage10Context", "stages.stage10.service", "Stage10Service"),
}


def _servicio_de_etapa(stage_num: int) -> tuple[type, type]:
    """(contexto, servicio) de la etapa; se importan al usarse para no cargar Outlook/pandas al arrancar."""
    import importlib

    import stages.context as contextos

    if stage_num not in _SERVICIOS:
        raise ValueError(f"Etapa {stage_num} sin runner interactivo")
    ctx_nombre, modulo, svc_nombre = _SERVICIOS[stage_num]
    return getattr(contextos, ctx_nombre), getattr(importlib.import_module(modulo), svc_nombre)


def run_session(session_id: str, stage_num: int) -> None:
    try:
        session = sessions.get_live_session(session_id)
    except KeyError:
        return

    _run_session_body(session_id, stage_num, session)


def _run_session_body(session_id: str, stage_num: int, session: dict) -> None:
    # COM de Outlook exige CoInitialize en cada hilo del ThreadPool.
    try:
        import pythoncom

        pythoncom.CoInitialize()
    except Exception:
        pass

    bus = session["bus"]
    events_path = sessions._events_path(session_id)
    ui = RecordingAdapter(WebAdapter(bus), events_path)
    params = session.get("params") or {}

    bus.publish("session.started", {"stage_num": stage_num, "params": params})
    sessions.update_session_status(session_id, "running")
    corrida = run_tracking.iniciar_corrida(
        run_id=f"web-{session_id}",
        year=session.get("year"),
        month=session.get("month"),
        stage_num=stage_num,
        mode="WEB",
        triggered_by=params.get("operator") or params.get("triggered_by"),
    )
    estado_corrida, resultado_corrida = "ERROR", None

    try:
        ctx_cls, service_cls = _servicio_de_etapa(stage_num)
        ctx = ctx_cls.from_api_params(params)
        if stage_num == 2 and (not ctx.fecha_inicio or not ctx.fecha_fin):
            raise ValueError("fecha_inicio y fecha_fin son obligatorias (dd/mm/yyyy)")
        result = service_cls().run(ctx, ui)
        resultado_corrida = result
        if result.get("ok") and not result.get("cancelled"):
            for aviso in run_tracking.revisar_consistencia(session.get("year"), session.get("month")):
                ui.log(f"Base de datos: {aviso}", level="warning")
        if result.get("cancelled"):
            estado_corrida = "CANCELLED"
            bus.publish("session.cancelled", result)
            sessions.update_session_status(session_id, "cancelled", result=result)
        elif result.get("ok"):
            estado_corrida = "OK"
            bus.publish("session.completed", result)
            sessions.update_session_status(session_id, "completed", result=result)
        else:
            bus.publish("session.failed", result)
            sessions.update_session_status(session_id, "failed", result=result)
    except SessionCancelled:
        estado_corrida = "CANCELLED"
        bus.publish("session.cancelled", {})
        sessions.update_session_status(session_id, "cancelled")
    except Exception as exc:
        resultado_corrida = {"error": str(exc)}
        bus.publish("session.failed", {"error": str(exc)})
        sessions.update_session_status(session_id, "failed", result={"error": str(exc)})
        ui.log(f"Error fatal: {exc}", level="error")
    finally:
        run_tracking.terminar_corrida(corrida, estado_corrida, resultado_corrida)
        sessions.release_session_lock_if_held(session_id)
        try:
            import pythoncom

            pythoncom.CoUninitialize()
        except Exception:
            pass
