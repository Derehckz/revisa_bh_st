"""Utilidades compartidas por las vistas del período."""
from __future__ import annotations

from typing import Any

import config
from domain.cells import texto_celda as _cell_str
from domain.periods import ruta_mes


def month_dir(year: int | str, month: str) -> str:
    return ruta_mes(config.RAIZ, year, month)


def excel_row_str(row_obj: Any, df_columns: Any, *names: str) -> str:
    for name in names:
        if name in df_columns:
            return _cell_str(row_obj.get(name))
    return ""


def classify_mail_flag(value: Any) -> str:
    text = _cell_str(value)
    if not text:
        return "pendiente"
    low = text.lower()
    if "❌" in text or "error" in low or "inválido" in low or "invalido" in low:
        return "error"
    if "omitido" in low:
        return "omitido"
    if "pendiente de confirmar" in low or "no confirmado" in low or "rebote" in low:
        return "error" if "rebote" in low else "pendiente"
    if "✅" in text or "enviado" in low:
        return "enviado"
    return "otro"


def fila_recordatorio_recepcion(estado: object, descartes: object, correo_recepcion: object) -> bool:
    """Un NO RECIBIDO sin descarte y con aviso del paso 5 ya recibió recordatorio."""
    estado_txt = _cell_str(estado).upper()
    if estado_txt != "NO RECIBIDO":
        return False
    if _cell_str(descartes):
        return False
    marca = _cell_str(correo_recepcion).lower()
    return "enviado" in marca
