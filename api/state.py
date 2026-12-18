"""Carpeta ``.state`` de la API (jobs y sesiones interactivas), bajo BH_RAIZ."""
from __future__ import annotations

import os

from settings import get_setting

_REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def raiz_estado() -> str:
    return os.path.abspath(get_setting("BH_RAIZ", _REPO_ROOT))


def state_dir(nombre: str) -> str:
    """``<BH_RAIZ>/.state/<nombre>``, creada si no existe."""
    path = os.path.join(raiz_estado(), ".state", nombre)
    os.makedirs(path, exist_ok=True)
    return path
