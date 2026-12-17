"""Tests de recomendación de siguiente paso."""
from __future__ import annotations

import os
import sys
import unittest

_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
_LIB = os.path.join(_REPO, "lib")
if _LIB not in sys.path:
    sys.path.insert(0, _LIB)

import stage_operations  # noqa: E402


def _stage(num: int, ui_status: str, *, enabled: bool = True, email: bool = False) -> dict:
    return {
        "stage_num": num,
        "description": f"Paso {num}",
        "enabled_for_api": enabled,
        "ui_status": ui_status,
        "is_email_stage": email,
        "prerequisites": {"ok": ui_status != "BLOCKED", "message": ""},
        "checklist": [],
    }


class TestRecommendNextAction(unittest.TestCase):
    def test_wait_when_running(self):
        rec = stage_operations.recommend_next_action(
            [_stage(2, "RUNNING")],
            kpis={"solicitud_exists": True},
            running_job={"id": "abc", "stage_num": 2},
        )
        self.assertEqual(rec["kind"], "wait")
        self.assertEqual(rec["stage_num"], 2)

    def test_run_step0_when_no_solicitud(self):
        stages = [_stage(0, "BLOCKED")]
        stages[0]["prerequisites"] = {"ok": False, "message": "Falta maestro"}
        rec = stage_operations.recommend_next_action(
            stages,
            kpis={"solicitud_exists": False},
        )
        self.assertEqual(rec["kind"], "run")
        self.assertEqual(rec["stage_num"], 0)

    def test_fix_blocked_after_solicitud(self):
        stages = [_stage(0, "OK"), _stage(2, "BLOCKED")]
        stages[1]["prerequisites"] = {"ok": False, "message": "Falta carpeta"}
        rec = stage_operations.recommend_next_action(
            stages,
            kpis={"solicitud_exists": True},
        )
        self.assertEqual(rec["kind"], "fix")
        self.assertEqual(rec["stage_num"], 2)

    def test_run_first_ready(self):
        stages = [
            _stage(0, "OK"),
            _stage(1, "OK"),
            _stage(2, "READY"),
            _stage(3, "READY"),
        ]
        rec = stage_operations.recommend_next_action(
            stages,
            kpis={"solicitud_exists": True, "recibidos": 10, "xml_files_in_month": 5},
        )
        self.assertEqual(rec["kind"], "run")
        self.assertEqual(rec["stage_num"], 2)

    def test_retry_on_error(self):
        stages = [_stage(4, "ERROR")]
        rec = stage_operations.recommend_next_action(
            stages,
            kpis={"solicitud_exists": True},
        )
        self.assertEqual(rec["kind"], "run")
        self.assertEqual(rec["stage_num"], 4)

    def test_reminders_after_stage3_ok_with_pending(self):
        stages = [
            _stage(0, "OK"),
            _stage(1, "OK"),
            _stage(2, "OK"),
            _stage(3, "OK"),
            _stage(4, "OK"),
            _stage(5, "OK"),
            _stage(6, "READY"),
        ]
        rec = stage_operations.recommend_next_action(
            stages,
            kpis={"solicitud_exists": True, "no_recibidos": 12},
        )
        self.assertEqual(rec["kind"], "reminders")
        self.assertEqual(rec["stage_num"], 1)
        self.assertTrue(rec.get("params", {}).get("reminders_only"))

    def test_correo_recepcion_pendiente_antes_de_esperar_boletas(self):
        stages = [
            _stage(0, "OK"),
            _stage(1, "OK"),
            _stage(2, "PENDING"),
            _stage(3, "PENDING"),
            _stage(4, "PENDING"),
            _stage(5, "PENDING"),
        ]
        stages[2]["status_detail"] = "Faltan 37 boleta(s). El plazo de recepción sigue abierto."
        stages[5]["status_detail"] = "Faltan 26 correo(s) de recepción."
        rec = stage_operations.recommend_next_action(
            stages,
            kpis={"solicitud_exists": True, "no_recibidos": 37, "total_rows": 64},
        )
        self.assertEqual(rec["kind"], "run")
        self.assertEqual(rec["stage_num"], 5)

    def test_inbound_ready_beats_reminders(self):
        stages = [
            _stage(0, "OK"),
            _stage(1, "OK"),
            _stage(2, "OK"),
            _stage(3, "OK"),
            _stage(4, "READY"),
            _stage(5, "READY"),
        ]
        rec = stage_operations.recommend_next_action(
            stages,
            kpis={"solicitud_exists": True, "no_recibidos": 8},
        )
        self.assertEqual(rec["kind"], "run")
        self.assertEqual(rec["stage_num"], 4)

    def test_espera_mientras_faltan_boletas_y_plazo_abierto(self):
        stages = [
            _stage(0, "OK"),
            _stage(1, "OK"),
            _stage(2, "PENDING"),
            _stage(3, "PENDING"),
            _stage(4, "PENDING"),
            _stage(5, "PENDING"),
            _stage(6, "READY"),
        ]
        for sn in (2, 3, 4):
            stages[sn]["status_detail"] = "Faltan 35 boleta(s). El plazo de recepción sigue abierto."
        stages[5]["status_detail"] = "Correos al día. Faltan 35 boleta(s)."
        rec = stage_operations.recommend_next_action(
            stages,
            kpis={
                "solicitud_exists": True,
                "no_recibidos": 35,
                "total_rows": 64,
                "faltan_boletas": 35,
                "plazo_recepcion_abierto": True,
                "correo_recepcion_pendiente": 0,
                "plazo_recordatorio_cumplido": False,
                "recordatorios_pendientes": 0,
            },
        )
        self.assertEqual(rec["kind"], "wait")
        self.assertEqual(rec["title"], "Esperar boletas")
        self.assertNotIn("Siguiente", rec["title"])

    def test_recordatorio_despues_del_plazo_si_falta_aviso(self):
        stages = [
            _stage(0, "OK"),
            _stage(1, "OK"),
            _stage(2, "PENDING"),
            _stage(3, "PENDING"),
            _stage(4, "PENDING"),
            _stage(5, "PENDING"),
            _stage(6, "READY"),
        ]
        stages[2]["status_detail"] = "Faltan 2 boleta(s). El plazo de recepción sigue abierto."
        stages[5]["status_detail"] = "Correos al día. Faltan 2 boleta(s)."
        rec = stage_operations.recommend_next_action(
            stages,
            kpis={
                "solicitud_exists": True,
                "no_recibidos": 2,
                "total_rows": 10,
                "faltan_boletas": 2,
                "plazo_recepcion_abierto": True,
                "correo_recepcion_pendiente": 0,
                "plazo_recordatorio_cumplido": True,
                "recordatorios_pendientes": 2,
            },
        )
        self.assertEqual(rec["kind"], "reminders")
        self.assertEqual(rec["stage_num"], 1)

    def test_step2_waiting_copy_when_no_xml(self):
        stages = [
            _stage(0, "OK"),
            _stage(1, "OK"),
            _stage(2, "READY"),
            _stage(3, "READY"),
        ]
        rec = stage_operations.recommend_next_action(
            stages,
            kpis={"solicitud_exists": True, "xml_files_in_month": 0},
        )
        self.assertEqual(rec["kind"], "run")
        self.assertEqual(rec["stage_num"], 2)
        self.assertIn("boletas", rec["title"].lower())



if __name__ == "__main__":
    unittest.main()
