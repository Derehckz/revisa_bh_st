"""Etiqueta única de período ("2026-Diciembre") para correos y corridas.

La implementación vive en `lib/domain/periods.py`; este módulo se conserva para los imports existentes.
"""
from __future__ import annotations

from domain.periods import MESES, etiqueta_periodo, leer_etiqueta, mes_numero, normalizar_mes

__all__ = ["MESES", "etiqueta_periodo", "leer_etiqueta", "mes_numero", "normalizar_mes"]
