"""Plazos del correo de solicitud: lee fecha/hora y las escribe en español."""
from __future__ import annotations

import re
from datetime import datetime

MESES = (
    "Enero",
    "Febrero",
    "Marzo",
    "Abril",
    "Mayo",
    "Junio",
    "Julio",
    "Agosto",
    "Septiembre",
    "Octubre",
    "Noviembre",
    "Diciembre",
)
_MES_NUM = {nombre.lower(): i for i, nombre in enumerate(MESES, start=1)}


def parse_fecha(value: object) -> datetime | None:
    text = " ".join(str(value or "").split())
    if not text:
        return None
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            pass
    match = re.fullmatch(r"(\d{1,2}) ([A-Za-zÁÉÍÓÚáéíóú]+) (\d{4})", text)
    if not match:
        return None
    day = int(match.group(1))
    month = _MES_NUM.get(match.group(2).lower())
    year = int(match.group(3))
    if not month:
        return None
    try:
        return datetime(year, month, day)
    except ValueError:
        return None


def parse_hora(value: object) -> str | None:
    text = " ".join(str(value or "").split())
    if not text:
        return None
    match = re.fullmatch(r"(\d{1,2}):(\d{2})(?::\d{2})?", text)
    if not match:
        return None
    hour = int(match.group(1))
    minute = int(match.group(2))
    if hour > 23 or minute > 59:
        return None
    return f"{hour:02d}:{minute:02d}"


def fecha_escrita(value: object) -> str | None:
    parsed = parse_fecha(value)
    if parsed is None:
        return None
    return f"{parsed.day} {MESES[parsed.month - 1]} {parsed.year}"


def plazo_escrito(fecha: object, hora: object) -> str | None:
    """Devuelve '17 Diciembre 2026 a las 19:00' o None si no se puede leer."""
    fecha_txt = fecha_escrita(fecha)
    hora_txt = parse_hora(hora)
    if not fecha_txt or not hora_txt:
        return None
    return f"{fecha_txt} a las {hora_txt}"
