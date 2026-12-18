"""Persistencia de datos XML de boletas."""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Optional

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from db.models import Boleta, BoletaXmlData
from db.session import SessionLocal


def _to_decimal(value) -> Optional[Decimal]:
    if value is None or str(value).strip() == "":
        return None
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None


def _archivo_de_boleta(boleta: Boleta) -> str:
    snapshot = boleta.solicitud_row if isinstance(boleta.solicitud_row, dict) else {}
    for campo in ("archivo_xml", "Archivo_XML_Usado"):
        valor = str(snapshot.get(campo) or "").strip()
        if valor and valor.lower() != "nan":
            return valor
    return ""


def _elegir_entre_candidatas(
    session,
    candidatas: list[Boleta],
    *,
    monto_bruto,
    rut_razon: Optional[str],
    archivo_xml: Optional[str],
    numero_boleta: Optional[str],
) -> Optional[Boleta]:
    """Un docente puede tener varias boletas el mismo mes; se elige la que corresponde."""
    if not candidatas:
        return None
    if len(candidatas) == 1:
        return candidatas[0]

    sin_xml = "__sin_xml__"
    ya_con_xml: dict[int, str] = {}
    for c in candidatas:
        xml = session.execute(
            select(BoletaXmlData).where(BoletaXmlData.boleta_id == c.id)
        ).scalar_one_or_none()
        ya_con_xml[c.id] = sin_xml if xml is None else str(xml.numero_boleta or "").strip()

    numero = str(numero_boleta or "").strip()
    if numero:
        for c in candidatas:
            if ya_con_xml[c.id] == numero:
                return c

    archivo = str(archivo_xml or "").strip()
    if archivo:
        por_archivo = [c for c in candidatas if _archivo_de_boleta(c) == archivo]
        if len(por_archivo) == 1:
            return por_archivo[0]
        if por_archivo:
            candidatas = por_archivo

    monto = _to_decimal(monto_bruto)
    if monto is not None:
        por_monto = [
            c
            for c in candidatas
            if c.monto_bruto == monto
            and (not rut_razon or not c.rut_razon or c.rut_razon == rut_razon)
        ]
        if len(por_monto) == 1:
            return por_monto[0]
        if por_monto:
            candidatas = por_monto

    # Mismo docente y mismo monto: usar la primera que todavía no tiene datos XML.
    for c in candidatas:
        if ya_con_xml[c.id] == sin_xml:
            return c
    return None


def _find_boleta(
    session,
    periodo_id: Optional[int],
    emplid: Optional[str],
    rut_sin_dv: Optional[str],
    *,
    monto_bruto=None,
    rut_razon: Optional[str] = None,
    archivo_xml: Optional[str] = None,
    numero_boleta: Optional[str] = None,
) -> Optional[Boleta]:
    if periodo_id is None:
        return None
    for identificador in (emplid, rut_sin_dv):
        if not identificador:
            continue
        candidatas = list(
            session.execute(
                select(Boleta)
                .where(Boleta.periodo_id == periodo_id, Boleta.emplid == identificador)
                .order_by(Boleta.id)
            ).scalars()
        )
        elegida = _elegir_entre_candidatas(
            session,
            candidatas,
            monto_bruto=monto_bruto,
            rut_razon=rut_razon,
            archivo_xml=archivo_xml,
            numero_boleta=numero_boleta,
        )
        if elegida is not None:
            return elegida
    return None


def upsert_boleta_xml_data(
    *,
    periodo_id: Optional[int],
    boleta_key: Optional[str],
    emplid: Optional[str],
    rut_sin_dv: Optional[str],
    datos: dict,
    observaciones_xml: Optional[str],
    monto_bruto=None,
    rut_razon: Optional[str] = None,
    archivo_xml: Optional[str] = None,
) -> bool:
    try:
        with SessionLocal() as session:
            boleta = None
            if periodo_id is not None and boleta_key:
                boleta = session.execute(
                    select(Boleta).where(Boleta.periodo_id == periodo_id, Boleta.boleta_key == boleta_key)
                ).scalar_one_or_none()
            if boleta is None:
                boleta = _find_boleta(
                    session,
                    periodo_id,
                    emplid,
                    rut_sin_dv,
                    monto_bruto=monto_bruto,
                    rut_razon=rut_razon,
                    archivo_xml=archivo_xml,
                    numero_boleta=str(datos.get("numeroBoleta", "")).strip() or None,
                )
            if boleta is None:
                return False

            row = session.execute(
                select(BoletaXmlData).where(BoletaXmlData.boleta_id == boleta.id)
            ).scalar_one_or_none()
            if row is None:
                row = BoletaXmlData(boleta_id=boleta.id)
                session.add(row)

            row.rut_emisor = f"{datos.get('rutEmisor', '')}{datos.get('dvEmisor', '')}".strip() or None
            row.rut_receptor = f"{datos.get('rutReceptor', '')}{datos.get('dvReceptor', '')}".strip() or None
            row.numero_boleta = str(datos.get("numeroBoleta", "")).strip() or None
            row.fecha_boleta = str(datos.get("fechaBoleta", "")).strip() or None
            row.total_honorarios = _to_decimal(datos.get("totalHonorarios"))
            row.liquido_honorarios = _to_decimal(datos.get("liquidoHonorarios"))
            row.impuesto_honorarios = _to_decimal(datos.get("impuestoHonorarios"))
            row.porcentaje_impuesto = _to_decimal(datos.get("porcentajeImpuesto"))
            row.descripcion_linea = str(datos.get("descripcionLinea", "")).strip() or None
            row.observaciones_xml = observaciones_xml
            row.updated_at = datetime.utcnow()

            session.commit()
            return True
    except SQLAlchemyError:
        return False
