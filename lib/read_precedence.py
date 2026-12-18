"""Precedencia de lectura, única para todo el backend.

1. La base de datos manda: KPIs del período, listados de boletas, informe final y estado de
   pago se leen de PostgreSQL (``BH_READ_FROM_DB=1``, valor por defecto).
2. El Excel del mes (``Solicitud.xlsx``) es el artefacto que escriben los pasos. Al terminar
   cada paso la base se alinea con él (``db.consistency``), así que ambas fuentes coinciden.
3. Avance muestra el Excel en vivo porque es el artefacto en edición; si no hay Excel en
   disco, Avance también se lee de la base.
4. Solo si la base no tiene el período (o no responde) se lee el Excel o los archivos del disco.
"""
from __future__ import annotations

from settings import get_bool_setting


def bd_manda() -> bool:
    """True si la base es la fuente de lectura (``BH_READ_FROM_DB``, activo por defecto)."""
    return get_bool_setting("BH_READ_FROM_DB", True)
