#!/usr/bin/env python3
"""Entrypoint CLI etapa 5 — delega en stages.stage5 (misma lógica que web)."""
import _sys_path  # noqa: F401
import argparse
import sys

import utils
from interaction.auto_adapter import AutoAdapter
from interaction.cli_adapter import CLIAdapter
from stages.context import Stage5Context
from stages.exit_codes import exit_code
from stages.stage5.service import Stage5Service


def main(args=None) -> int:
    if args is None:
        args = argparse.Namespace(force_resend=False, yes=False, send=False, year=None, month=None)
    utils.apply_non_interactive_from_args(args)
    ctx = Stage5Context.from_args(args)
    ui = AutoAdapter.from_args(args) if utils.is_non_interactive() else CLIAdapter()
    return exit_code(Stage5Service().run(ctx, ui))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Envío de correos de recepción de boletas")
    parser.add_argument(
        "--force-resend",
        action="store_true",
        help="Ignora idempotencia y reenvía aunque el correo ya esté marcado como exitoso.",
    )
    parser.add_argument(
        "--supervision-mode",
        choices=["batch", "per_mail"],
        default="batch",
        help="batch: confirmación por lote. per_mail: confirmar cada correo.",
    )
    utils.register_non_interactive_cli(parser, with_send=True)
    utils.register_period_args(parser)
    sys.exit(main(parser.parse_args()))
