"""Piezas comunes de las etapas sobre ``InteractionPort``."""
from __future__ import annotations

from typing import Any

from interaction.port import InteractionPort
from stages.exit_codes import EXIT_CANCELLED, EXIT_ERROR, EXIT_OK


def elegir_hoja(
    ui: InteractionPort,
    hojas: list[str],
    *,
    sheet: str | None = None,
    canonical: str = "Solicitud",
    mensaje: str = "Seleccione hoja:",
    icon: str = "📄",
) -> str:
    """La hoja pedida si existe; si hay una sola, esa; si no, la canónica; si no, se pregunta."""
    wanted = (sheet or "").strip()
    if wanted and wanted in hojas:
        return wanted
    if len(hojas) == 1:
        return hojas[0]
    import schema_validator

    found = schema_validator.find_sheet(hojas, canonical)
    if found:
        return found
    return str(ui.choose_option("Hoja Excel", mensaje, hojas, icon=icon))


def confirmar_contexto(
    ui: InteractionPort,
    titulo: str,
    rutas: list[tuple[str, Any]],
    *,
    vista_previa: list[str] | None = None,
    mensaje: str = "¿Continuar?",
) -> bool:
    """Muestra el contexto de ejecución y pide confirmación (el adaptador decide si pregunta)."""
    ui.table(titulo, [(str(k), str(v)) for k, v in rutas])
    for linea in vista_previa or []:
        ui.log(linea, level="info")
    return ui.confirm_yes_no("Continuar", mensaje, default=False)


def resultado(stage_num: int, code: int, **extra: Any) -> dict[str, Any]:
    """Resultado estándar de una etapa: ``ok``, ``return_code`` y ``cancelled`` si aplica."""
    out: dict[str, Any] = {"ok": code == EXIT_OK, "stage_num": stage_num, "return_code": code}
    if code == EXIT_CANCELLED:
        out["cancelled"] = True
    out.update(extra)
    return out


def error(stage_num: int, ui: InteractionPort, mensaje: str, **extra: Any) -> dict[str, Any]:
    ui.log(mensaje, level="error")
    return resultado(stage_num, EXIT_ERROR, error=mensaje, **extra)


def cancelado(stage_num: int, ui: InteractionPort, mensaje: str = "Proceso cancelado por el usuario.") -> dict:
    ui.log(mensaje, level="warning")
    return resultado(stage_num, EXIT_CANCELLED)
