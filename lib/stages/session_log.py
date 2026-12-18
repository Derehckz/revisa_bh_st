"""Log de archivo por ejecución de etapa, sin tocar el logging del proceso.

Limpiar los handlers del logger raíz, como se hacía antes, en el servidor borra los de la
API y los de otras sesiones. Aquí se agregan handlers propios (texto y JSONL) que solo
reciben los registros del hilo que ejecuta la etapa, y se quitan al terminar.
"""
from __future__ import annotations

import contextlib
import logging
import os
import threading
from collections.abc import Iterator


class _SoloEsteHilo(logging.Filter):
    def __init__(self) -> None:
        super().__init__()
        self._hilo = threading.get_ident()

    def filter(self, record: logging.LogRecord) -> bool:
        return record.thread == self._hilo


class _ExceptoEsteHilo(_SoloEsteHilo):
    def filter(self, record: logging.LogRecord) -> bool:
        return record.thread != self._hilo


@contextlib.contextmanager
def silenciar_hilo_actual() -> Iterator[None]:
    """Descarta lo que registre este hilo mientras dure el bloque; los demás hilos siguen registrando.

    A diferencia de ``logging.disable``, no apaga el logging de todo el proceso.
    """
    raiz = logging.getLogger()
    filtro = _ExceptoEsteHilo()
    destinos: list[logging.Filterer] = [raiz, *raiz.handlers]
    for destino in destinos:
        destino.addFilter(filtro)
    try:
        yield
    finally:
        for destino in destinos:
            destino.removeFilter(filtro)


@contextlib.contextmanager
def log_de_etapa(ruta_log_file: str, *, consola: bool = False) -> Iterator[str]:
    """Escribe en ``ruta_log_file`` (y su ``.jsonl``) lo que la etapa registre mientras dure el bloque.

    ``consola=True`` (CLI) también muestra los registros en la terminal, como antes.
    """
    import utils

    os.makedirs(os.path.dirname(ruta_log_file), exist_ok=True)
    raiz = logging.getLogger()
    nivel_previo = raiz.level
    if raiz.level == logging.NOTSET or raiz.level > logging.INFO:
        raiz.setLevel(logging.INFO)

    solo_hilo = _SoloEsteHilo()
    contexto = utils._ContextFilter()
    texto = logging.FileHandler(ruta_log_file, encoding="utf-8")
    texto.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s"))
    json_handler = logging.FileHandler(os.path.splitext(ruta_log_file)[0] + ".jsonl", encoding="utf-8")
    json_handler.setFormatter(utils._JsonFormatter())
    handlers: list[logging.Handler] = [texto, json_handler]
    if consola:
        from rich.logging import RichHandler

        rich_handler = RichHandler(rich_tracebacks=True, markup=True)
        rich_handler.setFormatter(logging.Formatter("%(message)s", datefmt="[%X]"))
        handlers.append(rich_handler)
    for handler in handlers:
        handler.setLevel(logging.INFO)
        handler.addFilter(solo_hilo)
        handler.addFilter(contexto)
        raiz.addHandler(handler)
    try:
        yield ruta_log_file
    finally:
        for handler in handlers:
            raiz.removeHandler(handler)
            try:
                handler.close()
            except Exception:
                pass
        raiz.setLevel(nivel_previo)
