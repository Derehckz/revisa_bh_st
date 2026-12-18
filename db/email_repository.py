"""Persistencia de eventos de correo en PostgreSQL."""
from __future__ import annotations

import logging

from datetime import UTC, datetime
from typing import Optional

from sqlalchemy.exc import SQLAlchemyError

from db import boleta_repository, file_repository
from db.models import EnvioEmail
from db.period_label import etiqueta_periodo, leer_etiqueta
from db.session import SessionLocal

_LOG = logging.getLogger(__name__)


def save_email_event(
    *,
    tipo_envio: str,
    to_email: str,
    cc_email: Optional[str] = None,
    subject: Optional[str] = None,
    estado: str = "PENDIENTE",
    error_detalle: Optional[str] = None,
    periodo_label: Optional[str] = None,
    year=None,
    month=None,
    fila: Optional[dict] = None,
    boleta_id: Optional[int] = None,
    docente_id: Optional[int] = None,
) -> bool:
    """Guarda el envío ligado a su período y, si se pasa la fila, a su boleta y docente."""
    if year is None or month is None:
        leido = leer_etiqueta(periodo_label)
        if leido is not None:
            year, month = leido
    label = etiqueta_periodo(year, month) or periodo_label
    periodo_id = file_repository.buscar_periodo_id(year, month) if label else None
    if boleta_id is None:
        boleta_id, docente_fila = boleta_repository.buscar_boleta_de_fila(periodo_id, fila)
        docente_id = docente_id or docente_fila
    try:
        with SessionLocal() as session:
            row = EnvioEmail(
                tipo_envio=tipo_envio,
                to_email=to_email,
                cc_email=cc_email,
                subject=subject,
                estado=estado,
                error_detalle=error_detalle,
                periodo_label=label,
                periodo_id=periodo_id,
                boleta_id=boleta_id,
                docente_id=docente_id,
                sent_at=datetime.now(UTC) if estado == "ENVIADO" else None,
            )
            session.add(row)
            session.commit()
            return True
    except SQLAlchemyError:
        _LOG.exception("Error de base de datos en save_email_event")
        return False
