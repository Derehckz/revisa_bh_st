#!/usr/bin/env python3
"""Entrypoint CLI etapa 9 — delega en stages.stage9."""
import _sys_path  # noqa: F401
import argparse
import sys

import utils
from interaction.auto_adapter import AutoAdapter
from interaction.cli_adapter import CLIAdapter
from stages.context import Stage9Context
from stages.exit_codes import exit_code
from stages.stage9.service import Stage9Service


def main(args=None) -> int:
    if args is None:
        args = argparse.Namespace(yes=False, year=None, month=None, sheet=None, agrupar_archivos=False)
    utils.apply_non_interactive_from_args(args)
    ctx = Stage9Context.from_args(args)
    ui = AutoAdapter(auto_accept_confirm=True) if utils.is_non_interactive() else CLIAdapter()
    return exit_code(Stage9Service().run(ctx, ui))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Agrupa por docente (carpetas IP/CFT)")
    utils.register_non_interactive_cli(parser)
    utils.register_period_args(parser)
    parser.add_argument(
        "--sheet",
        type=str,
        default=None,
        help="Hoja del Excel (por defecto Resumen Boletas si existe).",
    )
    parser.add_argument(
        "--agrupar-archivos",
        action="store_true",
        help="Copia PDF/XML de boletas (prefijo bhe_) desde la raíz del mes a cada carpeta de docente.",
    )
    sys.exit(main(parser.parse_args()))
