#!/usr/bin/env python3
"""Entrypoint CLI etapa 4 — delega en stages.stage4."""
import _sys_path  # noqa: F401
import argparse
import sys

import utils
from interaction.auto_adapter import AutoAdapter
from interaction.cli_adapter import CLIAdapter
from stages.context import Stage4Context
from stages.exit_codes import exit_code
from stages.stage4.service import Stage4Service


def main(args=None) -> int:
    if args is None:
        args = argparse.Namespace(
            strict=False, yes=False, year=None, month=None, sheet=None
        )
    utils.apply_non_interactive_from_args(args)
    ctx = Stage4Context.from_args(args)
    ui = AutoAdapter(auto_accept_confirm=True) if utils.is_non_interactive() else CLIAdapter()
    return exit_code(Stage4Service().run(ctx, ui))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Extracción de datos XML al Excel")
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Aborta si la Solicitud.xlsx no cumple el esquema canónico.",
    )
    parser.add_argument(
        "--sheet",
        type=str,
        default=None,
        help="Nombre de la hoja del Excel (ej. Solicitud).",
    )
    utils.register_non_interactive_cli(parser)
    utils.register_period_args(parser)
    sys.exit(main(parser.parse_args()))
