#!/usr/bin/env python3
"""Entrypoint CLI etapa 10 — delega en stages.stage10."""
import _sys_path  # noqa: F401
import argparse
import os
import sys
from multiprocessing import cpu_count

import utils
from interaction.auto_adapter import AutoAdapter
from interaction.cli_adapter import CLIAdapter
from stages.context import Stage10Context
from stages.exit_codes import EXIT_ERROR, exit_code
from stages.stage10.service import Stage10Service


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Revisa carpetas IP/CFT por mes y genera un Excel de revisión")
    parser.add_argument("--year", "-y", help="Año (carpeta)", type=str)
    parser.add_argument("--month", "-m", help="Mes (carpeta)", type=str)
    parser.add_argument("--institucion", "-i", help="Filtrar por institucion (IP o CFT)", type=str)
    parser.add_argument("--dry-run", action="store_true", help="No escribe marcadores ni archivos")
    parser.add_argument("--force", action="store_true", help="Forzar re-evaluación aunque exista .revisado")
    parser.add_argument("--no-mark", dest="mark", action="store_false", help="No crear archivo .revisado")
    parser.add_argument("--ocr", action="store_true", help="Forzar uso de OCR (si está disponible)")
    parser.add_argument("--rename", action="store_true", help="Estandarizar nombres de archivos (BHE_/CP_/IA_/CT_)")
    parser.add_argument(
        "--processes", type=int, default=max(1, cpu_count() - 1), help="Número de procesos paralelos"
    )
    utils.register_non_interactive_cli(parser)
    args = parser.parse_args(argv)
    utils.apply_non_interactive_from_args(args)

    if utils.is_non_interactive():
        args.year = args.year or os.environ.get("BH_YEAR", "").strip() or None
        args.month = args.month or os.environ.get("BH_MONTH", "").strip() or None
        if not args.year or not args.month:
            utils.print_error(
                "Modo no interactivo: indique --year y --month (carpetas del período) o defina BH_YEAR/BH_MONTH."
            )
            return EXIT_ERROR
    ui = AutoAdapter(auto_accept_confirm=True) if utils.is_non_interactive() else CLIAdapter()
    return exit_code(Stage10Service().run(Stage10Context.from_args(args), ui))


if __name__ == "__main__":
    sys.exit(main())
