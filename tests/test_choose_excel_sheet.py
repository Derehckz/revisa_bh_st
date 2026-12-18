"""Tests de selección de hoja Excel."""
from __future__ import annotations

import unittest

import terminal_ui
import utils


class TestChooseExcelSheet(unittest.TestCase):
    def setUp(self):
        terminal_ui.set_non_interactive(True)

    def test_explicit_sheet(self):
        hoja = utils.choose_excel_sheet(["Solicitud", "Pagos"], sheet="Pagos")
        self.assertEqual(hoja, "Pagos")

    def test_invalid_sheet_raises(self):
        with self.assertRaises(ValueError):
            utils.choose_excel_sheet(["Solicitud"], sheet="NoExiste")

    def test_canonical_fallback(self):
        hoja = utils.choose_excel_sheet(["datos", "Solicitud"], sheet=None)
        self.assertEqual(hoja, "Solicitud")


if __name__ == "__main__":
    unittest.main()
