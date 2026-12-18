from __future__ import annotations

import unittest

from db.state_projection import (
    classify_mail_recepcion_status,
    classify_recepcion_status,
    classify_xml_status,
)


class TestStateProjection(unittest.TestCase):
    def test_recepcion_ok(self):
        status, reason, mode = classify_recepcion_status(
            {
                "Estado_Recepcion": "RECIBIDO",
                "GLOSA": "IPST Convenio ... IST2588-JULIO",
                "descripcionLinea_XML": "IPST CONVENIO ... IST2588-JULIO",
            }
        )
        self.assertEqual(status, "RECIBIDO_OK")
        self.assertIsNone(reason)
        self.assertEqual(mode, "exacta")

    def test_recepcion_error_glosa(self):
        status, reason, mode = classify_recepcion_status(
            {
                "Estado_Recepcion": "RECIBIDO",
                "GLOSA": "IPST Convenio ... IST2588-JULIO",
                "descripcionLinea_XML": "IPST CONVENIO ... IST2588-JUNIO",
            }
        )
        self.assertEqual(status, "RECIBIDO_ERROR")
        self.assertEqual(reason, "glosa_incorrecta")
        self.assertEqual(mode, "distinta")

    def test_xml_status(self):
        self.assertEqual(classify_xml_status({"archivo_xml": "", "Observaciones_XML": ""}), "PENDIENTE")
        self.assertEqual(
            classify_xml_status({"archivo_xml": "a.xml", "Observaciones_XML": "Datos extraídos OK"}),
            "OK",
        )
        self.assertEqual(
            classify_xml_status({"archivo_xml": "a.xml", "Observaciones_XML": "Monto distinto"}),
            "ERROR",
        )

    def test_recepcion_vacia_o_nan_no_es_error(self):
        status, reason, _mode = classify_recepcion_status({"Estado_Recepcion": ""})
        self.assertEqual(status, "NO_RECIBIDO")
        self.assertEqual(reason, "sin_estado")
        status_nan, reason_nan, _mode_nan = classify_recepcion_status({"Estado_Recepcion": float("nan")})
        self.assertEqual(status_nan, "NO_RECIBIDO")
        self.assertEqual(reason_nan, "sin_estado")

    def test_mail_status(self):
        self.assertEqual(classify_mail_recepcion_status({"Correo_Recepcion_Enviado": ""}), "PENDIENTE")
        self.assertEqual(
            classify_mail_recepcion_status({"Correo_Recepcion_Enviado": "✅ Enviado (confirmación)"}),
            "ENVIADO_OK",
        )
        self.assertEqual(
            classify_mail_recepcion_status({"Correo_Recepcion_Enviado": "✅ Enviado (observación/reenvío)"}),
            "ENVIADO_PROBLEMA",
        )


if __name__ == "__main__":
    unittest.main()
