"""Lectura de celdas de Excel/pandas como texto."""
from __future__ import annotations

import math
from typing import Any

_VACIOS = frozenset({"nan", "none", "nat"})


def es_vacia(valor: Any) -> bool:
    """None, NaN, NaT o los textos 'nan'/'none'/'nat' (como los deja pandas al convertir)."""
    if valor is None:
        return True
    if isinstance(valor, float) and math.isnan(valor):
        return True
    try:
        import pandas as pd

        if pd.isna(valor) is True:
            return True
    except (TypeError, ValueError, ImportError):
        pass
    texto = str(valor).strip()
    return not texto or texto.lower() in _VACIOS


def texto_celda(valor: Any) -> str:
    """Texto de la celda sin espacios; vacío para celdas vacías, nunca 'nan'."""
    if es_vacia(valor):
        return ""
    return str(valor).strip()


def texto_entero(valor: Any) -> str:
    """Como `texto_celda`, pero '123.0' (entero leído como float) queda '123'."""
    texto = texto_celda(valor)
    if texto.endswith(".0") and texto[:-2].lstrip("-").isdigit():
        return texto[:-2]
    return texto
