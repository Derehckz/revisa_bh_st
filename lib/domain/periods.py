"""Meses en español, etiqueta de período ("2026-Diciembre") y carpeta del mes."""
from __future__ import annotations

import os
import re
import unicodedata
from typing import Optional

MESES = [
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
]


def _sin_tildes(texto: str) -> str:
    return "".join(
        c for c in unicodedata.normalize("NFD", texto) if unicodedata.category(c) != "Mn"
    )


def normalizar_mes(mes) -> Optional[str]:
    """Nombre canónico del mes ("Diciembre") o None si no se reconoce. Acepta 1-12 y 'setiembre'."""
    if mes is None:
        return None
    texto = str(mes).strip()
    if not texto:
        return None
    if texto.isdigit():
        n = int(texto)
        return MESES[n - 1] if 1 <= n <= 12 else None
    clave = _sin_tildes(texto).lower()
    if clave == "setiembre":
        clave = "septiembre"
    for nombre in MESES:
        if _sin_tildes(nombre).lower() == clave:
            return nombre
    return None


def mes_numero(mes) -> int:
    """1-12, o 0 si el mes no se reconoce."""
    nombre = normalizar_mes(mes)
    return MESES.index(nombre) + 1 if nombre else 0


def mes_anterior(mes, anio: int) -> Optional[tuple[str, int]]:
    n = mes_numero(mes)
    if not n:
        return None
    return (MESES[-1], anio - 1) if n == 1 else (MESES[n - 2], anio)


def etiqueta_periodo(anio, mes) -> Optional[str]:
    nombre = normalizar_mes(mes)
    try:
        anio_int = int(str(anio).strip())
    except (TypeError, ValueError):
        return None
    if not nombre:
        return None
    return f"{anio_int}-{nombre}"


def leer_etiqueta(label: Optional[str]) -> Optional[tuple[int, str]]:
    """Acepta "2026-Diciembre", "2026-DICIEMBRE", "Diciembre-2026" o "Diciembre 2026"."""
    if not label:
        return None
    partes = [p for p in re.split(r"[\s\-_/]+", str(label).strip()) if p]
    anio = next((p for p in partes if re.fullmatch(r"\d{4}", p)), None)
    mes = next((normalizar_mes(p) for p in partes if normalizar_mes(p)), None)
    if anio is None or mes is None:
        return None
    return int(anio), mes


def ruta_mes(raiz: str, anio, mes) -> str:
    """Carpeta del mes: <raiz>/<año>/<Mes>. El mes se usa tal cual llega (sin espacios extremos)."""
    return os.path.join(raiz, str(anio).strip(), str(mes).strip())
