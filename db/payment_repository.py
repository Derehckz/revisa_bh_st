"""Marca en la base qué boletas están pagadas, según la hoja Pagos de Contabilidad.

Cada fila de Pagos se cruza con su boleta por RUT del docente y número de boleta.
Estados de ``boletas.estado_pago``:

- PAGADO_AVISADO: Contabilidad la pagó y el docente recibió el correo de pago.
- PAGADO_SIN_AVISO: pagada, el correo de pago todavía no se envía.
- PAGADO_AVISO_ERROR: pagada, pero el correo de pago falló.

Las boletas que salen de la hoja Pagos (p. ej. se reimportó sin ellas) vuelven a vacío.
"""
from __future__ import annotations

import re
from typing import Any

from sqlalchemy import select

from db.models import Boleta, BoletaXmlData, Periodo
from db.session import SessionLocal
from domain.cells import texto_celda as _texto
from domain.money import folio
from domain.periods import mes_numero
from domain.rut import cuerpo as rut_cuerpo

PAGADO_AVISADO = "PAGADO_AVISADO"
PAGADO_SIN_AVISO = "PAGADO_SIN_AVISO"
PAGADO_AVISO_ERROR = "PAGADO_AVISO_ERROR"
ESTADOS_PAGADO = frozenset({PAGADO_AVISADO, PAGADO_SIN_AVISO, PAGADO_AVISO_ERROR})


def estado_desde_correo(correo: Any) -> str:
    texto = _texto(correo).lower()
    if "error" in texto or "❌" in texto:
        return PAGADO_AVISO_ERROR
    # "Omitido por idempotencia" significa que el correo ya había salido antes.
    if "enviad" in texto or "omitid" in texto:
        return PAGADO_AVISADO
    return PAGADO_SIN_AVISO


def _formato_pesos(value: Any) -> str:
    texto = _texto(value)
    if not texto:
        return ""
    try:
        return f"${float(texto):,.0f}".replace(",", ".")
    except ValueError:
        return texto


def _observacion(row: Any, estado: str, fecha_pago: str | None) -> str:
    partes = []
    liquido = _formato_pesos(row.get("Liquido Final")) or _formato_pesos(row.get("LÍQUIDO"))
    if liquido:
        partes.append(f"Líquido pagado {liquido}")
    fecha = _texto(fecha_pago)
    if fecha:
        partes.append(f"fecha {fecha}")
    correo = _texto(row.get("Correo Enviado"))
    if estado == PAGADO_SIN_AVISO:
        partes.append("correo de pago pendiente")
    elif correo:
        partes.append(correo)
    return " · ".join(partes)


class _IndiceBoletas:
    def __init__(self, session, periodo_id: int):
        self.boletas = list(
            session.execute(select(Boleta).where(Boleta.periodo_id == periodo_id)).scalars()
        )
        numeros = {
            x.boleta_id: folio(x.numero_boleta)
            for x in session.execute(
                select(BoletaXmlData).where(
                    BoletaXmlData.boleta_id.in_([b.id for b in self.boletas] or [-1])
                )
            ).scalars()
        }
        self.por_rut: dict[str, list[Boleta]] = {}
        self.por_rut_folio: dict[tuple[str, str], Boleta] = {}
        for b in self.boletas:
            cuerpo = rut_cuerpo(b.emplid)
            if not cuerpo:
                continue
            self.por_rut.setdefault(cuerpo, []).append(b)
            numero = numeros.get(b.id) or folio((b.solicitud_row or {}).get("numeroBoleta_XML"))
            if numero:
                self.por_rut_folio[(cuerpo, numero)] = b

    def buscar(self, rut: Any, numero_boleta: Any) -> Boleta | None:
        cuerpo = rut_cuerpo(rut)
        if not cuerpo:
            return None
        numero = folio(numero_boleta)
        if numero and (cuerpo, numero) in self.por_rut_folio:
            return self.por_rut_folio[(cuerpo, numero)]
        # Sin número que calce: sólo si el docente tiene una única boleta recibida OK.
        recibidas = [b for b in self.por_rut.get(cuerpo, []) if b.recepcion_status == "RECIBIDO_OK"]
        if len(recibidas) == 1 and not numero:
            return recibidas[0]
        return None


def _periodo(session, year: int | str, month: str) -> Periodo | None:
    num = mes_numero(month)
    if num < 1:
        return None
    return session.execute(
        select(Periodo).where(Periodo.anio == int(year), Periodo.mes_num == num)
    ).scalar_one_or_none()


def buscar_boleta_pagada(year: int | str, month: str, rut: Any, numero_boleta: Any) -> tuple[int | None, int | None]:
    """(boleta_id, docente_id) de una fila de Pagos."""
    with SessionLocal() as session:
        periodo = _periodo(session, year, month)
        if periodo is None:
            return None, None
        boleta = _IndiceBoletas(session, periodo.id).buscar(rut, numero_boleta)
        return (boleta.id, boleta.docente_id) if boleta else (None, None)


def project_pagos_dataframe(
    *, year: int | str, month: str, df, fecha_pago: str | None = None
) -> dict[str, int]:
    """Actualiza estado_pago / observaciones_pago de cada boleta según la hoja Pagos."""
    stats = {"updated": 0, "skipped": 0, "failed": 0, "sin_boleta": 0, "limpiadas": 0}
    with SessionLocal() as session:
        periodo = _periodo(session, year, month)
        if periodo is None:
            stats["failed"] = 1
            return stats
        indice = _IndiceBoletas(session, periodo.id)
        pagadas: set[int] = set()
        for _, row in df.iterrows():
            rut = row.get("ID") if "ID" in row.index else row.get("EMPLID")
            if not _texto(rut):
                stats["skipped"] += 1
                continue
            boleta = indice.buscar(rut, row.get("Número Boleta"))
            if boleta is None:
                stats["sin_boleta"] += 1
                continue
            estado = estado_desde_correo(row.get("Correo Enviado"))
            fecha = fecha_pago
            if not _texto(fecha):
                previa = re.search(r"fecha (\S+)", boleta.observaciones_pago or "")
                fecha = previa.group(1) if previa else None
            boleta.estado_pago = estado
            boleta.observaciones_pago = _observacion(row, estado, fecha) or None
            pagadas.add(boleta.id)
            stats["updated"] += 1
        for b in indice.boletas:
            if b.id not in pagadas and b.estado_pago in ESTADOS_PAGADO:
                b.estado_pago = None
                b.observaciones_pago = None
                stats["limpiadas"] += 1
        session.commit()
    return stats


def estados_pago_por_fila(df_solicitud, df_pagos) -> dict[Any, tuple[str, str]]:
    """{índice de fila de Solicitud: (estado_pago, observación)} cruzando la hoja Pagos con la Solicitud.

    Mismo cruce que la proyección a la base (RUT + número de boleta; sin número, la única
    boleta RECIBIDO del docente), para mostrar el estado cuando se lee el Excel local.
    """
    if df_pagos is None or df_solicitud is None:
        return {}
    por_rut: dict[str, list[Any]] = {}
    por_rut_folio: dict[tuple[str, str], Any] = {}
    for idx, fila in df_solicitud.iterrows():
        cuerpo = rut_cuerpo(fila.get("EMPLID"))
        if not cuerpo:
            continue
        por_rut.setdefault(cuerpo, []).append(idx)
        numero = folio(fila.get("numeroBoleta_XML"))
        if numero:
            por_rut_folio[(cuerpo, numero)] = idx

    def buscar(rut: Any, numero_boleta: Any):
        cuerpo = rut_cuerpo(rut)
        if not cuerpo:
            return None
        numero = folio(numero_boleta)
        if numero and (cuerpo, numero) in por_rut_folio:
            return por_rut_folio[(cuerpo, numero)]
        recibidas = [
            i for i in por_rut.get(cuerpo, [])
            if _texto(df_solicitud.at[i, "Estado_Recepcion"] if "Estado_Recepcion" in df_solicitud.columns else "").upper()
            == "RECIBIDO"
        ]
        if len(recibidas) == 1 and not numero:
            return recibidas[0]
        return None

    out: dict[Any, tuple[str, str]] = {}
    for _, row in df_pagos.iterrows():
        rut = row.get("ID") if "ID" in row.index else row.get("EMPLID")
        idx = buscar(rut, row.get("Número Boleta"))
        if idx is None:
            continue
        estado = estado_desde_correo(row.get("Correo Enviado"))
        out[idx] = (estado, _observacion(row, estado, None))
    return out
