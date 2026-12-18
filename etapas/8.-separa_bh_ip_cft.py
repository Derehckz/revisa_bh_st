#!/usr/bin/env python3
"""Entrypoint CLI etapa 8 — delega en stages.stage8."""
import _sys_path  # noqa: F401
import argparse
import sys

import utils
from interaction.auto_adapter import AutoAdapter
from interaction.cli_adapter import CLIAdapter
from stages.context import Stage8Context
from stages.exit_codes import exit_code
from stages.stage8.service import Stage8Service


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Separar BH por IP/CFT según Solicitud.xlsx")
    parser.add_argument("--dry-run", action="store_true", help="Simula las acciones sin copiar/mover archivos")
    parser.add_argument("--mover", action="store_true", help="Mover archivos en vez de copiar")
    parser.add_argument(
        "--no-interactive", action="store_true", help="No preguntar; usar --map para suministrar clasificaciones"
    )
    parser.add_argument("--map", type=str, help="CSV con mapeo RUT_SIN_DV,IP/CFT para clasificación no interactiva")
    parser.add_argument("--sheet", type=str, default=None, help="Hoja del Excel (ej. Solicitud).")
    utils.register_non_interactive_cli(parser)
    utils.register_period_args(parser)
    args = parser.parse_args(argv)
    utils.apply_non_interactive_from_args(args)
    if args.no_interactive:
        utils.force_non_interactive()
    ui = AutoAdapter(auto_accept_confirm=True) if utils.is_non_interactive() else CLIAdapter()
    return exit_code(Stage8Service().run(Stage8Context.from_args(args), ui))


if __name__ == "__main__":
    sys.exit(main())
