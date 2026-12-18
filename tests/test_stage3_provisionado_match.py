"""Regresión: fila PROVISIONADO no acepta boleta sin esa glosa; deja descarte claro."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import pandas as pd
from helpers import escribir_xml_boleta
from interaction.auto_adapter import AutoAdapter
from stages.stage3.revision_core import procesar_filas


class TestProvisionadoMatch(unittest.TestCase):
    def test_excel_provisionado_rechaza_xml_sin_provisionado(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            escribir_xml_boleta(
                root / "bhe_14635781-264.xml",
                rut="14635781",
                dv="4",
                receptor="65175242",
                total=30000,
                glosa="CFTST Convenio los Lagos JULIO",
                folio=264,
            )
            (root / "bhe_14635781-264.pdf").write_bytes(b"%PDF-1.4")

            df = pd.DataFrame(
                [
                    {
                        "EMPLID": "14635781-4",
                        "RUT_SIN_DV": "14635781",
                        "RUT RAZON": "65175242-6",
                        "GLOSA": "CFTST Convenio - PROVISIONADO",
                        "CUS_TOT_HON": 30000,
                        "NAME": "Test",
                    }
                ]
            )
            out, _ = procesar_filas(df, str(root), AutoAdapter())
            self.assertEqual(out.iloc[0]["Estado_Recepcion"], "NO RECIBIDO")
            obs = str(out.iloc[0]["Observaciones"])
            self.assertIn("PROVISIONADO", obs.upper())
            self.assertNotIn("XML", obs.upper())
            self.assertNotIn("LÍNEA", obs.upper())
            descartes = str(out.iloc[0]["Observacion_Descartes"])
            self.assertIn("PROVISIONADO", descartes.upper())
            self.assertIn("264", descartes)


if __name__ == "__main__":
    unittest.main()
