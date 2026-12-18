#!/usr/bin/env python3
"""Entrypoint CLI etapa 0 — delega en stages.stage0."""
import _sys_path  # noqa: F401
import argparse
import sys

import utils
from interaction.auto_adapter import AutoAdapter
from interaction.cli_adapter import CLIAdapter
from stages.context import Stage0Context
from stages.exit_codes import exit_code
from stages.stage0.service import Stage0Service

_EJEMPLOS = """
Ejemplos de uso:
  # Modo 1: Especificar mes y año (busca en carpeta de config)
  python etapas/0.-generar_solicitud.py --mes Abril --año 2026

  # Modo 2: Especificar rutas exactas
  python etapas/0.-generar_solicitud.py \\
    --ruta-maestro "e:\\Boletas Honorarios\\2026\\Abril\\MAESTRO_BH.xlsx" \\
    --ruta-bd "e:\\Boletas Honorarios\\BD-DOCENTES.xlsx" \\
    --ruta-salida "e:\\Boletas Honorarios\\2026\\Abril\\Solicitud.xlsx"
"""


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="PASO 0: Generador de Solicitud de Boletas",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=_EJEMPLOS,
    )
    parser.add_argument("--mes", type=str, default=None, help="Mes a procesar (por defecto se selecciona interactivo)")
    parser.add_argument("--año", type=int, default=None, help="Año a procesar (por defecto se selecciona interactivo)")
    parser.add_argument(
        "--ruta-abril",
        "--ruta-maestro",
        dest="ruta_maestro",
        type=str,
        help="Ruta completa al archivo maestro (sobreescribe --mes --año y --archivo-maestro)",
    )
    parser.add_argument(
        "--archivo-maestro",
        type=str,
        help="Nombre del archivo maestro dentro de la carpeta del mes (por ejemplo: MAESTRO_BH.xlsx).",
    )
    parser.add_argument("--ruta-bd", type=str, help="Ruta a BD-DOCENTES.xlsx")
    parser.add_argument("--ruta-salida", type=str, help="Ruta donde guardar Solicitud.xlsx (opcional)")
    utils.register_non_interactive_cli(parser)
    parser.add_argument(
        "--csv-nuevos-docentes",
        dest="csv_nuevos_docentes",
        type=str,
        default=None,
        help="CSV con altas (EMPLID|RUT, Correo_Personal, SEDE, Email_DP) para docentes no encontrados en BD; "
        "obligatorio con --yes si hay faltantes.",
    )
    args = parser.parse_args(argv)
    utils.apply_non_interactive_from_args(args)
    ui = AutoAdapter(auto_accept_confirm=True) if utils.is_non_interactive() else CLIAdapter()
    return exit_code(Stage0Service().run(Stage0Context.from_args(args), ui))


if __name__ == "__main__":
    sys.exit(main())
