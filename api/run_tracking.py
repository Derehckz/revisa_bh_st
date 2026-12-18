"""Registro de corridas en la base y revisión de consistencia tras un paso.

Lo usan por igual las sesiones web (``api/interactive/runner``) y los jobs por subprocess
(``api/operations``): la corrida la registra quien lanza la etapa, no la etapa.
"""
from __future__ import annotations

import logging

from stages.exit_codes import EXIT_CANCELLED, EXIT_OK

_LOG = logging.getLogger(__name__)
SIN_CORRIDA: tuple = (None, None)


def iniciar_corrida(
    *, run_id: str, year, month, stage_num: int, mode: str, triggered_by: str | None
) -> tuple:
    """(run_db_id, stage_db_id), o ``SIN_CORRIDA`` si la base no responde."""
    try:
        import stage_commands
        from db import pipeline_repository

        etapa = stage_commands.get_stage(int(stage_num)) or {}
        return pipeline_repository.iniciar_ejecucion_paso(
            run_id=run_id,
            year=year,
            month=month,
            stage_num=int(stage_num),
            stage_name=str(etapa.get("desc") or f"Paso {stage_num}"),
            mode=mode,
            triggered_by=triggered_by,
        )
    except Exception as exc:
        _LOG.warning("No se registró la corrida del paso %s en la base: %s", stage_num, exc)
        return SIN_CORRIDA


def estado_de_codigo(return_code: int) -> str:
    if return_code == EXIT_OK:
        return "OK"
    if return_code == EXIT_CANCELLED:
        return "CANCELLED"
    return "ERROR"


def terminar_corrida(corrida: tuple, status: str, result=None) -> None:
    if tuple(corrida or SIN_CORRIDA) == SIN_CORRIDA:
        return
    try:
        from db import pipeline_repository

        pipeline_repository.terminar_ejecucion_paso(*corrida, status=status, result=result)
    except Exception as exc:
        _LOG.warning("No se cerró la corrida en la base: %s", exc)


def revisar_consistencia(year, month) -> list[str]:
    """Alinea la base con el Excel del período y devuelve los avisos de lo que no se pudo alinear."""
    if year is None or not month:
        return []
    try:
        from db import consistency

        return list(consistency.reparar_y_revisar(year, month).get("avisos") or [])
    except Exception as exc:
        _LOG.warning("No se pudo revisar la consistencia de la base (%s %s): %s", month, year, exc)
        return [f"No se pudo revisar la consistencia de la base: {exc}"]
