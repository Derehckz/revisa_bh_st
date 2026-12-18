"""Parámetros, auditoría y traducción de errores compartidos por los routers."""
from __future__ import annotations

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Annotated

from fastapi import Depends, HTTPException, Path, Query

from api import security
from api.errors import ErrorDeDominio

_LOG = logging.getLogger("boletas.api")

MONTH_PATTERN = r"^[A-Za-zÁÉÍÓÚáéíóúÑñ]+$"
MEDIA_XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

Year = Annotated[int, Query(ge=2000, le=2100)]
Month = Annotated[str, Query(min_length=3, max_length=20, pattern=MONTH_PATTERN)]
PathYear = Annotated[int, Path(ge=2000, le=2100)]
PathMonth = Annotated[str, Path(min_length=3, max_length=20, pattern=MONTH_PATTERN)]
OptYear = Annotated[int | None, Query(ge=2000, le=2100)]
OptMonth = Annotated[str | None, Query(min_length=3, max_length=20, pattern=MONTH_PATTERN)]
JobId = Annotated[str, Path(pattern=security.ID_PATTERN)]
Operator = Annotated[str | None, Depends(security.get_operator_name)]

CON_API_KEY = [Depends(security.require_api_key)]


def audit_safe(action: str, **campos) -> None:
    """Registra un evento de auditoría; si la base falla, la operación ya hecha no se revierte."""
    try:
        from db import audit

        audit.record_event(action=action, **campos)
    except Exception as exc:
        _LOG.warning("No se registró el evento de auditoría %s: %s", action, exc)


@contextmanager
def errores_http(
    *mapeo: tuple[type[Exception], int], fallback: tuple[int, str] | None = None
) -> Iterator[None]:
    """Traduce excepciones a HTTPException según ``mapeo`` (en orden); ``fallback`` = (status, prefijo)."""
    try:
        yield
    except (HTTPException, ErrorDeDominio):
        raise
    except Exception as exc:
        for tipo, status in mapeo:
            if isinstance(exc, tipo):
                raise HTTPException(status_code=status, detail=str(exc)) from exc
        if fallback is None:
            raise
        status, prefijo = fallback
        raise HTTPException(status_code=status, detail=f"{prefijo}: {exc}") from exc
