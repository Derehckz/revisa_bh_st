"""Códigos de salida comunes de las etapas (CLI y runner)."""
from __future__ import annotations

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_CANCELLED = 2


def exit_code(result) -> int:
    """Traduce el resultado de un servicio o de un `main()` legacy a código de salida.

    `None` cuenta como error: toda etapa debe declarar explícitamente que terminó bien.
    """
    if isinstance(result, dict):
        if result.get("ok"):
            return EXIT_OK
        return EXIT_CANCELLED if result.get("cancelled") else EXIT_ERROR
    if result is True:
        return EXIT_OK
    if result is None or result is False:
        return EXIT_ERROR
    if isinstance(result, int):
        return result
    return EXIT_ERROR
