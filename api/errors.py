"""Errores de dominio de la API: los servicios los lanzan y la app los traduce a HTTP."""
from __future__ import annotations

from typing import Any


class ErrorDeDominio(Exception):
    status_code = 400

    def __init__(self, detail: Any) -> None:
        super().__init__(detail if isinstance(detail, str) else str(detail))
        self.detail = detail


class NotFound(ErrorDeDominio):
    status_code = 404


class Conflict(ErrorDeDominio):
    status_code = 409


class Invalid(ErrorDeDominio):
    status_code = 422
