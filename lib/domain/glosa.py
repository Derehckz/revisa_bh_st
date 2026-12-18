"""Glosa de la boleta: normalización, comparación con la solicitada y marca de provisionado."""
from __future__ import annotations

import re
import unicodedata

_PREFIJOS_INSTITUCIONALES = ("ipst", "cftst")
# Variantes con error de tipeo que aparecen en glosas reales.
_MARCAS_PROVISIONADO = ("provisionado", "provisonado", "provs")


def normalizar(texto: object) -> str:
    """Minúsculas sin tildes; signos de formato unificados en un espacio (no cambia palabras ni meses)."""
    s = str(texto or "").strip().lower()
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c))
    # "IST2588-JULIO" y "IST2588 - JULIO" quedan iguales; JUNIO vs JULIO sigue distinto.
    s = re.sub(r"[^a-z0-9]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def normalizar_compacta(texto: object) -> str:
    """Sin espacios ni año final: 'FDI CST2588' = 'FDICST2588', 'JULIO 2026' = 'JULIO'."""
    return re.sub(r"20\d{2}$", "", normalizar(texto).replace(" ", ""))


def _prefijo_institucional(glosa_compacta: str) -> tuple[str | None, str]:
    for pref in _PREFIJOS_INSTITUCIONALES:
        if glosa_compacta.startswith(pref):
            return pref, glosa_compacta[len(pref):]
    return None, glosa_compacta


def clasificar_coincidencia(glosa_solicitada: object, glosa_boleta: object) -> str:
    """'exacta', 'prefijo_omitido' (falta IPST/CFTST en una) o 'distinta'.

    Sin glosa en la boleta se considera exacta. Un prefijo cambiado (IPST vs CFTST) es distinta.
    """
    g_sol = normalizar_compacta(glosa_solicitada)
    g_bol = normalizar_compacta(glosa_boleta)
    if not g_bol or g_sol == g_bol:
        return "exacta"
    pref_sol, cuerpo_sol = _prefijo_institucional(g_sol)
    pref_bol, cuerpo_bol = _prefijo_institucional(g_bol)
    if bool(pref_sol) != bool(pref_bol) and cuerpo_sol == cuerpo_bol:
        return "prefijo_omitido"
    return "distinta"


def coinciden(glosa_solicitada: object, glosa_boleta: object) -> bool:
    return clasificar_coincidencia(glosa_solicitada, glosa_boleta) != "distinta"


def es_provisionado(texto: object) -> bool:
    """Glosa de arrastre/provisión, tolerando los errores de tipeo conocidos."""
    t = str(texto or "").lower()
    return any(m in t for m in _MARCAS_PROVISIONADO)


def contiene_provisionado_literal(texto: object) -> bool:
    """Solo la palabra 'provisionado' (lo que usan la clave de boleta y el arrastre)."""
    return "provisionado" in str(texto or "").lower()
