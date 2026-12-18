"""Tests de adaptadores de interacción."""
from __future__ import annotations

import unittest

from interaction.auto_adapter import AutoAdapter
from interaction.port import PromptRequest
from interaction.types import InteractionKind


class TestAutoAdapter(unittest.TestCase):
    def test_confirm_reject_without_send(self):
        ui = AutoAdapter(allow_send=False, auto_accept_confirm=False)
        resp = ui.ask(
            PromptRequest(
                kind=InteractionKind.CONFIRM,
                title="t",
                message="m",
            )
        )
        self.assertEqual(resp.action, "reject")

    def test_confirm_accept_with_send_flag(self):
        ui = AutoAdapter(allow_send=True, auto_accept_confirm=True)
        resp = ui.ask(
            PromptRequest(
                kind=InteractionKind.CONFIRM,
                title="t",
                message="m",
            )
        )
        self.assertEqual(resp.action, "accept")


if __name__ == "__main__":
    unittest.main()
