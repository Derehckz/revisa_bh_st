"""Persistencia de datos XML de boletas."""
from __future__ import annotations

import logging

from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from typing import Optional

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from db import file_repository
from db.models import Boleta, BoletaXmlData
from db.session import SessionLocal
from domain.cells import texto_entero as _texto_fila
from domain.rut import compacto as _rut_compacto

_LOG = logging.getLogger(__name__)


def _to_decimal(value) -> Optional[Decimal]:
    if value is None or str(value).strip() == "":
        return None
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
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
            from db.boleta_repository import buscar_boleta

            boleta = buscar_boleta(
                session,
                periodo_id=periodo_id,
                boleta_key=boleta_key,
                emplid=emplid,
                rut_sin_dv=rut_sin_dv,
                rut_razon=rut_razon,
                monto=_to_decimal(monto_bruto),
                para_xml=True,
                numero_boleta=str(datos.get("numeroBoleta", "")).strip() or None,
                archivo_xml=archivo_xml,
            )
            if boleta is None:
                return False

            row = session.execute(
                select(BoletaXmlData).where(BoletaXmlData.boleta_id == boleta.id)
            ).scalar_one_or_none()
            if row is None:
                row = BoletaXmlData(boleta_id=boleta.id)
                session.add(row)

            archivo_id = file_repository.ligar_archivos_a_boleta(
                session,
                periodo_id=periodo_id,
                boleta_id=boleta.id,
                archivo_xml=archivo_xml or boleta.descripcion,
            )
            if archivo_id is not None:
                row.archivo_id = archivo_id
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
            row.updated_at = datetime.now(UTC)

            session.commit()
            return True
    except SQLAlchemyError:
        _LOG.exception("Error de base de datos en upsert_boleta_xml_data")
        return False


def sincronizar_xml_desde_fila(
    session,
    boleta: Boleta,
    fila: Optional[dict],
    *,
    cache: Optional[dict] = None,
    archivos: Optional[list] = None,
) -> bool:
    """Copia a boleta_xml_data lo que el paso 4 dejó en las columnas *_XML de la Solicitud.

    El Excel es la fuente que ve el operador; así la base no queda atrás aunque un
    guardado puntual del paso 4 haya fallado.
    """
    if not isinstance(fila, dict) or "numeroBoleta_XML" not in fila:
        return False
    numero = _texto_fila(fila.get("numeroBoleta_XML"))
    if cache is not None:
        row = cache.get(boleta.id)
    else:
        row = session.execute(
            select(BoletaXmlData).where(BoletaXmlData.boleta_id == boleta.id)
        ).scalar_one_or_none()
    if not numero:
        # El paso 4 ya limpió el XML de esta fila (p. ej. se cambió el archivo en el paso 3).
        if row is not None:
            session.delete(row)
            if cache is not None:
                cache.pop(boleta.id, None)
            return True
        return False
    if row is None:
        row = BoletaXmlData(boleta_id=boleta.id)
        session.add(row)
        if cache is not None:
            cache[boleta.id] = row
    row.numero_boleta = numero
    row.rut_emisor = _rut_compacto(fila.get("rutEmisorCompleto_XML")) or row.rut_emisor
    row.rut_receptor = _rut_compacto(fila.get("rutReceptorCompleto_XML")) or row.rut_receptor
    row.fecha_boleta = _texto_fila(fila.get("fechaBoleta_XML")) or row.fecha_boleta
    for campo, columna in (
        ("total_honorarios", "totalHonorarios_XML"),
        ("liquido_honorarios", "liquidoHonorarios_XML"),
        ("impuesto_honorarios", "impuestoHonorarios_XML"),
        ("porcentaje_impuesto", "porcentajeImpuesto_XML"),
    ):
        valor = _to_decimal(_texto_fila(fila.get(columna)))
        if valor is not None:
            setattr(row, campo, valor)
    row.descripcion_linea = _texto_fila(fila.get("descripcionLinea_XML")) or row.descripcion_linea
    row.observaciones_xml = _texto_fila(fila.get("Observaciones_XML")) or row.observaciones_xml
    archivo_id = file_repository.ligar_archivos_a_boleta(
        session,
        periodo_id=boleta.periodo_id,
        boleta_id=boleta.id,
        archivo_xml=_texto_fila(fila.get("archivo_xml")) or boleta.descripcion,
        archivos_del_periodo=archivos,
    )
    if archivo_id is not None:
        row.archivo_id = archivo_id
    row.updated_at = datetime.now(UTC)
    return True


def xml_desalineado(row: Optional[BoletaXmlData], fila: Optional[dict]) -> bool:
    """True si ``sincronizar_xml_desde_fila`` cambiaría los datos XML guardados."""
    if not isinstance(fila, dict) or "numeroBoleta_XML" not in fila:
        return False
    numero = _texto_fila(fila.get("numeroBoleta_XML"))
    if not numero:
        return row is not None
    if row is None or row.numero_boleta != numero:
        return True
    textos = (
        ("rut_emisor", _rut_compacto(fila.get("rutEmisorCompleto_XML"))),
        ("rut_receptor", _rut_compacto(fila.get("rutReceptorCompleto_XML"))),
        ("fecha_boleta", _texto_fila(fila.get("fechaBoleta_XML"))),
        ("descripcion_linea", _texto_fila(fila.get("descripcionLinea_XML"))),
        ("observaciones_xml", _texto_fila(fila.get("Observaciones_XML"))),
    )
    if any(valor and getattr(row, campo) != valor for campo, valor in textos):
        return True
    for campo, columna in (
        ("total_honorarios", "totalHonorarios_XML"),
        ("liquido_honorarios", "liquidoHonorarios_XML"),
        ("impuesto_honorarios", "impuestoHonorarios_XML"),
        ("porcentaje_impuesto", "porcentajeImpuesto_XML"),
    ):
        valor = _to_decimal(_texto_fila(fila.get(columna)))
        if valor is not None and getattr(row, campo) != valor:
            return True
    return False
