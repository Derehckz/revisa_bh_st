"""Mensajes de observación orientados al docente (sin jerga de Excel/XML)."""
from __future__ import annotations

import re
from typing import Any

from domain import money
from domain.cells import texto_celda as _texto
from domain.glosa import es_provisionado as _es_provisionado
from domain.rut import con_guion as _rut_legible
from domain.rut import normalizado_con_k as _rut_normalizado


def format_monto_cl(valor: object) -> str:
    """'$206.000' para el docente; 'N/A' si no hay monto."""
    return money.format_monto_cl(valor, vacio="N/A")


folio_desde_archivo = money.folio_desde_archivo


_MESES = (
    "enero", "febrero", "marzo", "abril", "mayo", "junio",
    "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre",
)


def _sin_tildes(texto: str) -> str:
    import unicodedata

    base = unicodedata.normalize("NFKD", texto.lower())
    return "".join(c for c in base if not unicodedata.combining(c))


def _mes_en_texto(texto: str) -> str:
    t = _sin_tildes(texto)
    for mes in _MESES:
        if mes in t:
            return mes
    return ""


def _monto_a_numero(valor: object) -> float | None:
    texto = _texto(valor).replace("$", "").strip()
    if not texto:
        return None
    try:
        return float(texto)
    except ValueError:
        pass
    try:
        return float(texto.replace(".", "").replace(",", "."))
    except ValueError:
        return None


def comparar_boleta_con_solicitud(fila: dict[str, Any] | Any) -> list[dict[str, str]]:
    """
    Diferencias entre lo que envió el docente y lo que pedía la solicitud.

    Cada elemento: campo, enviado, esperado, explicacion (en lenguaje del docente).
    Solo se incluyen campos que realmente difieren y que se pueden comparar.
    """
    get = fila.get if hasattr(fila, "get") else (lambda k, d=None: getattr(fila, k, d))
    items: list[dict[str, str]] = []

    # --- Glosa ---------------------------------------------------------
    glosa_pedida = _texto(get("GLOSA", ""))
    glosa_boleta = _texto(get("descripcionLinea_XML", ""))
    if glosa_pedida and glosa_boleta:
        try:
            from stages.stage3.revision_core import glosas_coinciden

            coincide = glosas_coinciden(glosa_pedida, glosa_boleta)
        except Exception:
            coincide = True
        if not coincide:
            pistas: list[str] = []
            prov_ped = _es_provisionado(glosa_pedida)
            prov_bol = _es_provisionado(glosa_boleta)
            if prov_ped and not prov_bol:
                pistas.append("La solicitud es PROVISIONADO y la boleta no lo indica.")
            elif prov_bol and not prov_ped:
                pistas.append("La boleta indica PROVISIONADO pero la solicitud no lo pedía.")
            mes_ped = _mes_en_texto(glosa_pedida)
            mes_bol = _mes_en_texto(glosa_boleta)
            if mes_ped and mes_bol and mes_ped != mes_bol:
                pistas.append(
                    f"La boleta menciona {mes_bol.capitalize()} y esta solicitud es de {mes_ped.capitalize()}."
                )
            if not pistas:
                pistas.append("Revise el convenio, el código y el mes: deben ser los mismos de la solicitud.")
            items.append(
                {
                    "campo": "Glosa",
                    "enviado": glosa_boleta,
                    "esperado": glosa_pedida,
                    "explicacion": (
                        "La glosa es la descripción del servicio que va dentro de la boleta. "
                        "Debe corresponder a esta solicitud para que podamos reconocerla y aceptarla. "
                        + " ".join(pistas)
                    ),
                }
            )

    # --- Monto ---------------------------------------------------------
    monto_ped = _monto_a_numero(get("CUS_TOT_HON", ""))
    monto_bol = _monto_a_numero(get("totalHonorarios_XML", ""))
    if monto_ped is not None and monto_bol is not None and abs(monto_ped - monto_bol) > 0.01:
        items.append(
            {
                "campo": "Monto bruto",
                "enviado": format_monto_cl(monto_bol),
                "esperado": format_monto_cl(monto_ped),
                "explicacion": (
                    "El monto bruto de la boleta debe ser exactamente el de esta solicitud. "
                    "Si es distinto no podemos aceptarla."
                ),
            }
        )

    # --- Razón social (receptor) ---------------------------------------
    rut_ped = _rut_normalizado(get("RUT RAZON", ""))
    rut_bol = _rut_normalizado(get("rutReceptorCompleto_XML", ""))
    if rut_ped and rut_bol and rut_ped != rut_bol:
        nombre_ped = _texto(get("NOMBRE RAZON", ""))
        nombre_bol = _texto(get("nombreReceptor_XML", ""))
        esperado = f"{nombre_ped} (RUT {_rut_legible(rut_ped)})" if nombre_ped else f"RUT {_rut_legible(rut_ped)}"
        enviado = f"{nombre_bol} (RUT {_rut_legible(rut_bol)})" if nombre_bol else f"RUT {_rut_legible(rut_bol)}"
        items.append(
            {
                "campo": "Razón social a quien se emite",
                "enviado": enviado,
                "esperado": esperado,
                "explicacion": (
                    "La boleta debe estar emitida a nombre de la razón social de esta solicitud "
                    "(nombre y RUT del receptor), no a otra institución."
                ),
            }
        )

    return items


def resumen_diferencias(items: list[dict[str, str]]) -> str:
    """«la glosa», «la glosa y el monto», «la glosa, el monto y la razón social»."""
    nombres = {
        "Glosa": "la glosa",
        "Monto bruto": "el monto",
        "Razón social a quien se emite": "la razón social",
    }
    partes = [nombres.get(i["campo"], i["campo"].lower()) for i in items]
    if not partes:
        return ""
    if len(partes) == 1:
        return partes[0]
    return ", ".join(partes[:-1]) + " y " + partes[-1]


def _institucion_corta(glosa: str) -> str:
    g = str(glosa or "").strip()
    gu = g.upper()
    if "CFT" in gu or "CST" in gu:
        return "CFT"
    if "IPST" in gu or "IP " in gu or gu.startswith("IP"):
        return "IP"
    return ""


def explicar_descarte_docente(
    archivo: str,
    motivo: str,
    *,
    monto_solicitado: object = None,
    glosa_solicitada: str = "",
    monto_boleta: object = None,
) -> str:
    """Una frase que el docente entiende (monto + glosa pedida)."""
    folio = folio_desde_archivo(archivo)
    motivo_l = str(motivo or "").lower()
    monto_ped = format_monto_cl(monto_solicitado) if monto_solicitado not in (None, "") else ""
    monto_bh = format_monto_cl(monto_boleta) if monto_boleta not in (None, "") else ""
    glosa = str(glosa_solicitada or "").strip()
    inst = _institucion_corta(glosa)
    pedida = f" ({inst})" if inst else ""

    # Extraer montos del motivo técnico si vienen embebidos
    if not monto_bh:
        m = re.search(r"monto xml\s*\(([^)]+)\)", motivo_l)
        if m:
            monto_bh = format_monto_cl(m.group(1))
    if not monto_ped:
        m = re.search(r"monto de esta línea\s*\(([^)]+)\)", motivo_l)
        if m:
            monto_ped = format_monto_cl(m.group(1))
        else:
            m2 = re.search(r"distinto al monto[^(]*\(([^)]+)\)", motivo_l)
            if m2:
                monto_ped = format_monto_cl(m2.group(1))

    glosa_boleta = ""
    m_glosa = re.search(r"\(boleta:\s*«([^»]*)»\)", str(motivo or ""))
    if m_glosa:
        glosa_boleta = m_glosa.group(1).strip()
    dice = f" Su boleta dice: «{glosa_boleta}»." if glosa_boleta else ""

    if "glosa/provisión" in motivo_l or "provision" in motivo_l and "inconsistente" in motivo_l:
        if _es_provisionado(glosa):
            return (
                f"La boleta nº {folio}"
                + (f" por {monto_bh}" if monto_bh and monto_bh != "N/A" else "")
                + " no incluye «PROVISIONADO» en la glosa."
                + dice
                + f" La solicitud{pedida} pedía: «{glosa or 'PROVISIONADO'}»."
            )
        return (
            f"La boleta nº {folio} indica PROVISIONADO en la glosa, "
            f"pero la solicitud{pedida} no lo pedía."
            + dice
            + (f" La solicitud pedía: «{glosa}»." if glosa else "")
        )

    if "glosa distinta" in motivo_l:
        return (
            f"La boleta nº {folio} tiene una glosa distinta a la solicitada."
            + dice
            + (f" La solicitud pedía: «{glosa}»." if glosa else " Debe regenerar con la glosa exacta del correo de solicitud.")
        )

    if "monto" in motivo_l and ("distinto" in motivo_l or "diferente" in motivo_l):
        return (
            f"Recibimos la boleta nº {folio} por {monto_bh or 'otro monto'}, "
            f"pero esta solicitud{pedida} es por {monto_ped or 'el monto indicado en el correo'}."
        )

    if "ya asignada" in motivo_l or "otra línea" in motivo_l:
        return (
            f"La boleta nº {folio}"
            + (f" ({monto_bh})" if monto_bh and monto_bh != "N/A" else "")
            + " ya quedó asociada a otra solicitud suya del mismo período."
        )

    if "rut receptor" in motivo_l or "razón" in motivo_l:
        m_rut = re.search(
            r"rut receptor xml\s*\(([^)]*)\).*?rut razón[^(]*\(([^)]*)\)", str(motivo or ""), re.I
        )
        if m_rut:
            return (
                f"La boleta nº {folio} está emitida al RUT {_rut_legible(m_rut.group(1))}, "
                f"pero esta solicitud{pedida} debe emitirse a la razón social con RUT "
                f"{_rut_legible(m_rut.group(2))}."
            )
        return (
            f"La boleta nº {folio} está emitida a otra razón social / RUT receptor "
            f"distinto al de esta solicitud{pedida}."
        )

    if "rut emisor" in motivo_l:
        m_em = re.search(
            r"rut emisor xml\s*\(([^)]*)\).*?docente\s*\(([^)]*)\)", str(motivo or ""), re.I
        )
        if m_em:
            return (
                f"La boleta nº {folio} fue emitida por el RUT {m_em.group(1).strip()} (sin dígito verificador), "
                f"pero el docente de esta solicitud tiene el RUT {m_em.group(2).strip()}."
            )
        return f"La boleta nº {folio} no coincide con su RUT de emisor."

    if "falta pdf" in motivo_l or "pdf pareado" in motivo_l:
        return f"Llegó el XML de la boleta nº {folio} pero falta el PDF correspondiente."

    if "pdf sin xml" in motivo_l:
        return f"Llegó el PDF de la boleta nº {folio} pero falta el XML correspondiente."

    return f"La boleta nº {folio} no pudo validarse contra lo solicitado{pedida}."


def observacion_principal_docente(
    descartes: list[str],
    fila: dict[str, Any] | Any,
) -> str:
    """Texto corto de Observaciones (correo + Excel) en voz del docente."""
    glosa = str(getattr(fila, "get", lambda k, d=None: fila.get(k, d) if hasattr(fila, "get") else d)("GLOSA", "") or "")
    if hasattr(fila, "get"):
        glosa = str(fila.get("GLOSA", "") or "")
        monto = fila.get("CUS_TOT_HON", "")
    else:
        glosa = str(getattr(fila, "GLOSA", "") or "")
        monto = getattr(fila, "CUS_TOT_HON", "")

    monto_txt = format_monto_cl(monto)
    inst = _institucion_corta(glosa)
    pedida = f" de {inst}" if inst else ""
    joined = " | ".join(descartes).lower()

    if "glosa/provisión" in joined or ("provision" in joined and "inconsistente" in joined):
        if _es_provisionado(glosa):
            return (
                f"Recibimos su boleta{pedida} por {monto_txt}, pero la glosa no incluye "
                f"«PROVISIONADO» como pedimos. Debe anular y regenerar con la glosa: «{glosa}»."
            )
        return (
            f"Recibimos su boleta{pedida} por {monto_txt} con glosa PROVISIONADO, "
            f"pero esa solicitud no pedía PROVISIONADO. Regenerar con la glosa: «{glosa}»."
        )

    if "glosa distinta" in joined:
        return (
            f"Recibimos su boleta{pedida} por {monto_txt}, pero la glosa no coincide "
            f"con la solicitada. Debe anular y regenerar con la glosa exacta: «{glosa}»."
        )

    if "ya asignada" in joined or "otra línea" in joined:
        return (
            f"La boleta que envió ya quedó asociada a otra solicitud suya del período "
            f"(esta es por {monto_txt}{pedida})."
        )

    if "monto" in joined and "distinto" in joined:
        return (
            f"Recibimos boleta(s) suyas, pero ninguna por el monto de esta solicitud "
            f"({monto_txt}{pedida}). Revise el monto del correo de solicitud y regenere."
        )

    if "rut receptor" in joined:
        return (
            f"La boleta no está emitida a la razón social / RUT de esta solicitud "
            f"({monto_txt}{pedida})."
        )

    if not descartes:
        return (
            f"Aún no recibimos una boleta válida por {monto_txt}{pedida} "
            f"con la glosa solicitada."
        )

    return (
        f"La boleta enviada no coincide con la solicitud{pedida} por {monto_txt}. "
        f"Revise monto, glosa y razón social del correo de solicitud."
    )


def detalle_descartes_docente(
    descartes_raw: str | list[str],
    fila: dict[str, Any] | Any,
) -> str:
    """Lista legible para el correo (una frase por archivo revisado)."""
    if isinstance(descartes_raw, str):
        parts = [p.strip() for p in descartes_raw.split(";") if p.strip()]
    else:
        parts = [str(p).strip() for p in (descartes_raw or []) if str(p).strip()]

    if hasattr(fila, "get"):
        glosa = str(fila.get("GLOSA", "") or "")
        monto = fila.get("CUS_TOT_HON", "")
    else:
        glosa = str(getattr(fila, "GLOSA", "") or "")
        monto = getattr(fila, "CUS_TOT_HON", "")

    lines: list[str] = []
    for part in parts:
        if ":" in part:
            archivo, motivo = part.split(":", 1)
            archivo, motivo = archivo.strip(), motivo.strip()
        else:
            archivo, motivo = "boleta", part
        # monto boleta desde motivo si viene
        m = re.search(r"monto XML\s*\(([^)]+)\)", motivo, re.I)
        monto_bh = m.group(1) if m else None
        lines.append(
            explicar_descarte_docente(
                archivo,
                motivo,
                monto_solicitado=monto,
                glosa_solicitada=glosa,
                monto_boleta=monto_bh,
            )
        )
    return "\n".join(f"• {ln}" for ln in lines)


def codigo_descarte(observacion: str | None) -> str | None:
    """Motivo principal de ``Observacion_Descartes`` como código estable para la UI.

    Reconoce las frases que arman ``detalle_descartes_docente`` y los motivos técnicos de
    revisión; si se cambian esos textos, hay que revisar este orden.
    """
    d = str(observacion or "").strip().lower()
    if not d:
        return None
    if "provisionado" in d or "glosa/provisión" in d or "glosa/provision" in d:
        return "glosa_provisionado"
    if "ya quedó asociada" in d or "ya asignada" in d or "otra solicitud" in d:
        return "asignada_otra_solicitud"
    if "monto" in d and ("distinto" in d or "pero esta solicitud" in d or "por $" in d):
        return "monto_distinto"
    if "razón social" in d or "rut receptor" in d or "razón" in d:
        return "razon_social_distinta"
    if "rut emisor" in d:
        return "rut_emisor_distinto"
    return "otro"
