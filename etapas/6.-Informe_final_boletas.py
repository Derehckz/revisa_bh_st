#!/usr/bin/env python3
"""Entrypoint CLI etapa 6 — delega en stages.stage6."""
import _sys_path  # noqa: F401
import argparse
import sys

import utils
from interaction.auto_adapter import AutoAdapter
from interaction.cli_adapter import CLIAdapter
from stages.context import Stage6Context
from stages.exit_codes import exit_code
from stages.stage6.service import Stage6Service


def main(args=None) -> int:
    if args is None:
        args = argparse.Namespace(yes=False, year=None, month=None, sheet=None)
    utils.apply_non_interactive_from_args(args)
    ui = AutoAdapter(auto_accept_confirm=True) if utils.is_non_interactive() else CLIAdapter()
    return exit_code(Stage6Service().run(Stage6Context.from_args(args), ui))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Informe final de boletas (hoja Resumen)")
    parser.add_argument(
        "--sheet",
        type=str,
        default=None,
        help="Hoja de origen en Solicitud.xlsx (por defecto Solicitud).",
    )
    utils.register_non_interactive_cli(parser)
    utils.register_period_args(parser)
    sys.exit(main(parser.parse_args()))
