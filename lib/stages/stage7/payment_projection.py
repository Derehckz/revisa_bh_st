"""Compatibilidad: la proyección de la hoja Pagos vive en `db/payment_repository.py`."""
from __future__ import annotations

from db.payment_repository import (
    ESTADOS_PAGADO,
    PAGADO_AVISADO,
    PAGADO_AVISO_ERROR,
    PAGADO_SIN_AVISO,
    buscar_boleta_pagada,
    estado_desde_correo,
    folio,
    project_pagos_dataframe,
    rut_cuerpo,
)

__all__ = [
    "ESTADOS_PAGADO",
    "PAGADO_AVISADO",
    "PAGADO_AVISO_ERROR",
    "PAGADO_SIN_AVISO",
    "buscar_boleta_pagada",
    "estado_desde_correo",
    "folio",
    "project_pagos_dataframe",
    "rut_cuerpo",
]
