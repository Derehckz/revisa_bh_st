"""Tests de contexto operativo (prerequisitos, overview)."""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from unittest.mock import patch

_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if _REPO not in sys.path:
    sys.path.insert(0, _REPO)
_LIB = os.path.join(_REPO, "lib")
if _LIB not in sys.path:
    sys.path.insert(0, _LIB)

import stage_operations  # noqa: E402


class TestStageOperations(unittest.TestCase):
    def test_prerequisites_summary_blocks_on_failed(self):
        checklist = [
            {"id": "a", "label": "A", "ok": True, "blocking": True},
            {"id": "b", "label": "B", "ok": False, "blocking": True, "message": "falta B"},
        ]
        summary = stage_operations.prerequisites_summary(checklist)
        self.assertFalse(summary["ok"])
        self.assertIn("b", summary["failed_ids"])

    def test_ui_status_blocked_without_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(stage_operations.config, "RAIZ", tmp):
                st = stage_operations.ui_status_for_stage(1, 2026, "Mayo", jobs=[])
        self.assertEqual(st, "BLOCKED")

    def test_ui_status_ok_from_filesystem_log(self):
        with tempfile.TemporaryDirectory() as tmp:
            log_dir = os.path.join(tmp, "2026", "Mayo", "logs_extraccion")
            os.makedirs(log_dir)
            log_path = os.path.join(log_dir, "log_20260526_115506.txt")
            with open(log_path, "w", encoding="utf-8") as f:
                f.write("Proceso completado return_code=0\n")
            with patch.object(stage_operations.config, "RAIZ", tmp):
                with patch("email_outbox.stats_by_status", return_value={}):
                    overview = stage_operations.period_overview(2026, "Mayo", jobs=[])
            stage2 = next(s for s in overview["stages"] if s["stage_num"] == 2)
            self.assertEqual(stage2["ui_status"], "OK")
            self.assertIsNotNone(stage2["last_job"])
            self.assertEqual(stage2["last_job"]["source"], "filesystem")

    def test_ui_status_ignores_api_request_noise_logs(self):
        with tempfile.TemporaryDirectory() as tmp:
            solicitud_dir = os.path.join(tmp, "2026", "Agosto")
            os.makedirs(solicitud_dir)
            with open(os.path.join(solicitud_dir, "Solicitud.xlsx"), "wb") as f:
                f.write(b"PK")
            log_dir = os.path.join(solicitud_dir, "logs_envios")
            os.makedirs(log_dir)
            with open(os.path.join(log_dir, "envio_boletas.log"), "w", encoding="utf-8") as f:
                f.write("2026-08-21 12:15:23,740 [INFO] api.request\n")
            with patch.object(stage_operations.config, "RAIZ", tmp):
                with patch("email_outbox.stats_by_status", return_value={}):
                    overview = stage_operations.period_overview(2026, "Agosto", jobs=[])
            stage0 = next(s for s in overview["stages"] if s["stage_num"] == 0)
            stage1 = next(s for s in overview["stages"] if s["stage_num"] == 1)
            self.assertEqual(stage0["ui_status"], "OK")
            self.assertNotEqual(stage1["ui_status"], "OK")

    def test_pasos_quedan_pendientes_si_faltan_boletas(self):
        import pandas as pd

        with tempfile.TemporaryDirectory() as tmp:
            month_dir = os.path.join(tmp, "2026", "Diciembre")
            os.makedirs(month_dir)
            pd.DataFrame(
                [
                    {
                        "NAME": "Ana",
                        "Estado_Recepcion": "RECIBIDO",
                        "archivo_xml": "bhe_1-1.xml",
                        "Observaciones_XML": "Datos extraídos OK",
                        "Correo_Recepcion_Enviado": "✅ Enviado (confirmación)",
                    },
                    {
                        "NAME": "Beto",
                        "Estado_Recepcion": "NO RECIBIDO",
                        "archivo_xml": "",
                        "Observaciones_XML": "Archivo XML no encontrado",
                        "Correo_Recepcion_Enviado": "",
                    },
                ]
            ).to_excel(os.path.join(month_dir, "Solicitud.xlsx"), index=False)
            with open(os.path.join(month_dir, "bhe_1-1.xml"), "w", encoding="utf-8") as f:
                f.write("<x/>")
            with patch.object(stage_operations.config, "RAIZ", tmp):
                with patch.object(stage_operations, "_plazo_recepcion_abierto", return_value=True):
                    step2 = stage_operations.ui_status_for_stage(2, 2026, "Diciembre", jobs=[])
                    step3 = stage_operations.ui_status_for_stage(3, 2026, "Diciembre", jobs=[])
                    step5 = stage_operations.ui_status_for_stage(5, 2026, "Diciembre", jobs=[])
                with patch.object(stage_operations, "_plazo_recepcion_abierto", return_value=False):
                    step3_cerrado = stage_operations.ui_status_for_stage(3, 2026, "Diciembre", jobs=[])
            self.assertEqual(step2, "PENDING")
            self.assertEqual(step3, "PENDING")
            self.assertEqual(step5, "PENDING")
            self.assertEqual(step3_cerrado, "OK")

    def test_paso5_correos_al_dia_si_faltan_boletas(self):
        import pandas as pd

        with tempfile.TemporaryDirectory() as tmp:
            month_dir = os.path.join(tmp, "2026", "Diciembre")
            os.makedirs(month_dir)
            pd.DataFrame(
                [
                    {
                        "NAME": "Ana",
                        "Estado_Recepcion": "RECIBIDO",
                        "archivo_xml": "bhe_1-1.xml",
                        "Observaciones_XML": "Datos extraídos OK",
                        "Correo_Recepcion_Enviado": "✅ Enviado (confirmación)",
                    },
                    {
                        "NAME": "Beto",
                        "Estado_Recepcion": "NO RECIBIDO",
                        "archivo_xml": "",
                        "Observaciones_XML": "Archivo XML no encontrado",
                        "Correo_Recepcion_Enviado": "✅ Enviado (observación/reenvío)",
                    },
                ]
            ).to_excel(os.path.join(month_dir, "Solicitud.xlsx"), index=False)
            with open(os.path.join(month_dir, "bhe_1-1.xml"), "w", encoding="utf-8") as f:
                f.write("<x/>")
            with patch.object(stage_operations.config, "RAIZ", tmp):
                with patch.object(stage_operations, "_plazo_recepcion_abierto", return_value=True):
                    status, detail = stage_operations.ui_status_detail_for_stage(
                        5, 2026, "Diciembre", jobs=[]
                    )
            self.assertEqual(status, "PENDING")
            self.assertEqual(detail, "Correos al día. Faltan 1 boleta(s).")

    def test_plazo_recordatorio_antes_de_la_hora(self):
        with patch(
            "period_mail_config.get_deadlines",
            return_value={
                "fecha_limite_recordatorio": "18 Diciembre 2099",
                "horario_recordatorio": "09:00",
            },
        ):
            self.assertFalse(stage_operations._plazo_recordatorio_cumplido(2099, "Diciembre"))
        with patch(
            "period_mail_config.get_deadlines",
            return_value={
                "fecha_limite_recordatorio": "1 Enero 2000",
                "horario_recordatorio": "09:00",
            },
        ):
            self.assertTrue(stage_operations._plazo_recordatorio_cumplido(2000, "Enero"))

    def test_period_overview_structure(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, "2026", "Mayo"), exist_ok=True)
            with patch.object(stage_operations.config, "RAIZ", tmp):
                with patch(
                    "email_outbox.stats_by_status",
                    return_value={"pending": 1},
                ):
                    overview = stage_operations.period_overview(2026, "Mayo", jobs=[])
        self.assertEqual(overview["period"]["year"], 2026)
        self.assertEqual(overview["period"]["month"], "Mayo")
        self.assertIn("status", overview["period"])
        self.assertIn("stages", overview)
        self.assertGreater(len(overview["stages"]), 0)
        self.assertEqual(overview["outbox_stats"], {"pending": 1})


if __name__ == "__main__":
    unittest.main()
