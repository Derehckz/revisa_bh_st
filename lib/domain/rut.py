"""RUT chileno: limpieza, cuerpo, DV y variantes usadas en nombres de archivo SII.

Hay varias heurísticas porque las fuentes difieren (EMPLID con DV pegado, RUT con
guion, nombres bhe_<cuerpo>-<folio>). Cada función documenta cuál reproduce.
"""
from __future__ import annotations

import re
from typing import Any

from domain.cells import texto_celda, texto_entero


def limpiar(rut: Any) -> str:
    """Quita puntos, guiones, espacios y nbsp; DV en mayúscula. Conserva el DV."""
    if rut is None:
        return ""
    return re.sub(r"[\.\-\s\u00A0]", "", str(rut)).upper()


def compacto(rut: Any) -> str | None:
    """Como `limpiar` sobre una celda (vacía → None)."""
    texto = texto_entero(rut).replace(".", "").replace("-", "").replace(" ", "").upper()
    return texto or None


def solo_digitos(rut: Any) -> str:
    """Solo los dígitos (pierde una K final)."""
    if rut is None:
        return ""
    return re.sub(r"\D", "", str(rut))


def separar(rut: Any) -> tuple[str, str]:
    """(cuerpo, dv) a partir de `limpiar`; ('', '') si no alcanza para ambos."""
    limpio = limpiar(rut)
    if len(limpio) > 1:
        return limpio[:-1], limpio[-1:]
    return "", ""


def cuerpo(rut: Any) -> str:
    """Parte numérica sin DV ni ceros a la izquierda.

    Con guion, el DV es lo que sigue al último guion; sin guion, el último carácter
    (así vienen los RUT en la hoja Pagos).
    """
    raw = texto_celda(rut).upper().replace(".", "").replace(" ", "")
    if not raw:
        return ""
    if "-" in raw:
        raw = raw.rsplit("-", 1)[0]
    elif len(raw) >= 2:
        raw = raw[:-1]
    return re.sub(r"\D", "", raw).lstrip("0")


def cuerpo_emplid(rut: Any) -> str:
    """Cuerpo para EMPLID de la Solicitud: sin guion, solo se quita el DV si hay 8+ dígitos."""
    raw = str(rut or "").strip().upper().replace(".", "").replace(" ", "")
    if not raw or raw in {"NAN", "NONE"}:
        return ""
    if "-" in raw:
        return re.sub(r"\D", "", raw.split("-", 1)[0])
    digitos = re.sub(r"\D", "", raw)
    if len(digitos) >= 8:
        return digitos[:-1]
    return digitos


def normalizado_con_k(rut: Any) -> str:
    """Dígitos y K, sin ceros a la izquierda (para comparar RUT con DV)."""
    return re.sub(r"[^0-9K]", "", texto_celda(rut).upper()).lstrip("0")


def con_guion(rut: Any) -> str:
    """'12345678-9'; si no hay al menos cuerpo y DV, devuelve el texto original."""
    limpio = normalizado_con_k(rut)
    if len(limpio) < 2:
        return texto_celda(rut)
    return f"{limpio[:-1]}-{limpio[-1]}"


def clave_pago(valor: Any) -> str:
    """RUT para cruzar pagos: '12345678-9', sin ceros a la izquierda; conserva caracteres raros."""
    raw = str(valor or "").strip().upper().replace(".", "")
    if not raw or raw.lower() == "nan":
        return ""
    raw = raw.replace(" ", "")
    if "-" not in raw and len(raw) >= 2:
        raw = f"{raw[:-1]}-{raw[-1]}"
    if "-" in raw:
        cuerpo_rut, dv = raw.rsplit("-", 1)
        raw = f"{cuerpo_rut.lstrip('0') or '0'}-{dv}"
    return raw


def con_puntos(rut: Any) -> str:
    """'65.175.239-6' a partir de un RUT con DV en cualquier formato."""
    limpio = limpiar(rut)
    if len(limpio) < 2:
        return limpio
    cuerpo_rut, dv = limpio[:-1], limpio[-1]
    rev = cuerpo_rut[::-1]
    grupos = [rev[i : i + 3] for i in range(0, len(rev), 3)]
    return ".".join(g[::-1] for g in grupos[::-1]) + f"-{dv}"


def variantes_prefijo_archivo(rut: Any) -> list[str]:
    """Cuerpos posibles para el prefijo bhe_<RUT>-NNN de los archivos SII.

    Los archivos usan el RUT sin DV (bhe_7819594-511). Si el Excel trae el RUT
    con DV pegado (78195940), también se ofrece el cuerpo sin el último dígito.
    """
    raw = str(rut or "").strip().upper().replace(".", "").replace(" ", "")
    if not raw:
        return []
    variantes: list[str] = []
    if "-" in raw:
        c = re.sub(r"\D", "", raw.split("-", 1)[0])
        if c:
            variantes.append(c)
    d = solo_digitos(raw)
    if d:
        variantes.append(d)
        if "-" not in raw and len(d) >= 8:
            variantes.append(d[:-1])
    out: list[str] = []
    for v in variantes:
        if not v:
            continue
        sin_ceros = v.lstrip("0") or "0"
        for cand in (v, sin_ceros):
            if cand not in out:
                out.append(cand)
    return out
