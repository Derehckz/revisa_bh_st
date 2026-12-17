"""Abrir archivos locales del proyecto (misma máquina que la API / Outlook)."""
from __future__ import annotations

import logging
import os
import subprocess
import sys
from typing import Any

import config
import stage_commands


def _safe_under_raiz(path: str) -> bool:
    try:
        root = os.path.abspath(config.RAIZ)
        target = os.path.abspath(path)
        return os.path.commonpath([root, target]) == root
    except ValueError:
        return False


def resolve_period_dir(year: int | str, month: str) -> str:
    month_dir = os.path.abspath(os.path.join(config.RAIZ, str(year), str(month).strip()))
    if not _safe_under_raiz(month_dir):
        raise ValueError("Ruta fuera de la carpeta del proyecto.")
    if not os.path.isdir(month_dir):
        raise FileNotFoundError(f"No existe la carpeta: {month_dir}")
    return month_dir


def resolve_period_file(year: int | str, month: str, *, name: str = "Solicitud.xlsx") -> str:
    month_dir = resolve_period_dir(year, month)
    path = os.path.abspath(os.path.join(month_dir, name))
    if not _safe_under_raiz(path):
        raise ValueError("Ruta fuera de la carpeta del proyecto.")
    if not os.path.isfile(path):
        raise FileNotFoundError(f"No existe: {path}")
    return path


def _start_local(path: str) -> None:
    try:
        if sys.platform == "darwin":
            _open_on_mac(path)
            return
        os.startfile(path)  # type: ignore[attr-defined]
    except AttributeError as e:
        raise RuntimeError(
            "Abrir local solo está disponible en Windows o macOS, con la API en este equipo."
        ) from e
    except (OSError, subprocess.CalledProcessError) as e:
        logging.warning("No se pudo abrir %s: %s", path, e)
        detail = e
        if isinstance(e, subprocess.CalledProcessError) and e.stderr:
            detail = str(e.stderr).strip() or e
        raise RuntimeError(
            f"No se pudo abrir. Ábrelo manualmente: {path}. Detalle: {detail}"
        ) from e


def _open_on_mac(path: str) -> None:
    """Finder debe abrir la ruta. `open` desde la API en segundo plano no muestra ventana."""
    kind = "folder" if os.path.isdir(path) else "file"
    script = """
on run argv
    set targetPath to item 1 of argv
    set targetItem to POSIX file targetPath
    if (item 2 of argv) is "folder" then
        tell application "Finder"
            activate
            open targetItem
        end tell
    else
        tell application "Finder" to open targetItem
    end if
end run
"""
    subprocess.run(
        ["osascript", "-e", script, path, kind],
        check=True,
        capture_output=True,
        text=True,
    )


def open_local_file(path: str) -> dict[str, Any]:
    """Abre un archivo con la app asociada (Excel, Vista Previa, etc.)."""
    abs_path = os.path.abspath(path)
    if not _safe_under_raiz(abs_path):
        raise ValueError("Ruta fuera de la carpeta del proyecto.")
    if not os.path.isfile(abs_path):
        raise FileNotFoundError(f"No existe: {abs_path}")

    _start_local(abs_path)
    return {
        "ok": True,
        "path": abs_path,
        "filename": os.path.basename(abs_path),
        "message": f"Abriendo {os.path.basename(abs_path)}…",
    }


def open_local_folder(path: str) -> dict[str, Any]:
    """Abre una carpeta en el Finder o en el Explorador."""
    abs_path = os.path.abspath(path)
    if not _safe_under_raiz(abs_path):
        raise ValueError("Ruta fuera de la carpeta del proyecto.")
    if not os.path.isdir(abs_path):
        raise FileNotFoundError(f"No existe la carpeta: {abs_path}")

    _start_local(abs_path)
    return {
        "ok": True,
        "path": abs_path,
        "filename": os.path.basename(abs_path),
        "message": f"Abriendo carpeta {os.path.basename(abs_path)}…",
    }


def open_stage_primary(year: int | str, month: str, stage_num: int) -> dict[str, Any]:
    path = stage_commands.primary_output_for_stage(stage_num, year, month)
    if not path:
        raise FileNotFoundError(
            f"No hay artefacto principal del paso {stage_num} en {month} {year}."
        )
    return open_local_file(path)
