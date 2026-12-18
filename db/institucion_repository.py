"""Instituciones (razón social a quien se emite) según el LOCATION de la Solicitud."""
from __future__ import annotations

from datetime import UTC, datetime
from typing import Optional

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from db.models import Institucion
from domain.cells import texto_celda as _texto
from domain.institutions import POR_LOCATION

TIPO_POR_LOCATION = {str(loc): inst.tipo for loc, inst in POR_LOCATION.items()}


def codigo_location(valor) -> str:
    texto = _texto(valor)
    if texto.endswith(".0") and texto[:-2].isdigit():
        texto = texto[:-2]
    return texto


def asegurar_institucion(session, fila: Optional[dict], cache: Optional[dict] = None) -> Optional[int]:
    """Crea o completa la institución de la fila y devuelve su id.

    ``cache`` (código LOCATION -> fila, precargado) evita una consulta por boleta en el lote.
    """
    if not isinstance(fila, dict):
        return None
    codigo = codigo_location(fila.get("LOCATION"))
    if not codigo:
        return None
    rut = _texto(fila.get("RUT RAZON"))
    nombre = _texto(fila.get("NOMBRE RAZON"))
    direccion = _texto(fila.get("DireccionRazon"))

    if cache is not None and codigo in cache:
        row = cache[codigo]
    else:
        row = session.execute(
            select(Institucion).where(Institucion.codigo_location == codigo)
        ).scalar_one_or_none()
    if row is None:
        nueva = Institucion(
            codigo_location=codigo,
            tipo=TIPO_POR_LOCATION.get(codigo, "OTRO"),
            rut_razon=rut[:16],
            nombre_razon=nombre[:256],
            direccion_razon=direccion[:256] or None,
        )
        try:
            with session.begin_nested():
                session.add(nueva)
                session.flush()
            row = nueva
        except IntegrityError:
            # Otro proceso la creó entre la consulta y el insert: se usa esa.
            row = session.execute(
                select(Institucion).where(Institucion.codigo_location == codigo)
            ).scalar_one()
        if cache is not None:
            cache[codigo] = row
        if row is nueva:
            return row.id

    cambio = False
    if rut and row.rut_razon != rut[:16]:
        row.rut_razon = rut[:16]
        cambio = True
    if nombre and row.nombre_razon != nombre[:256]:
        row.nombre_razon = nombre[:256]
        cambio = True
    if direccion and row.direccion_razon != direccion[:256]:
        row.direccion_razon = direccion[:256]
        cambio = True
    if cambio:
        row.updated_at = datetime.now(UTC)
    return row.id
