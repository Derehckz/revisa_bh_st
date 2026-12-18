"""Correo de observación: qué envió el docente vs qué se esperaba."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "lib"))

import email_templates  # noqa: E402
from stages.docente_mensajes import comparar_boleta_con_solicitud, resumen_diferencias  # noqa: E402
from stages.stage3.revision_core import glosa_recibida_es_valida, glosa_xml_de_fila  # noqa: E402
from stages.stage5 import mail as mail_ops  # noqa: E402

GLOSA = "CFTST Convenio los Lagos Código FDI CST2588-DICIEMBRE"


def _fila(**extra):
    base = {
        "Estado_Recepcion": "RECIBIDO CON ERROR",
        "GLOSA": GLOSA,
        "CUS_TOT_HON": "190000",
        "RUT RAZON": "65175242-6",
        "NOMBRE RAZON": "CORPORACION CFT DE PRUEBA",
        "numeroBoleta_XML": "666",
        "descripcionLinea_XML": "CFTST CONVENIO LOS LAGOS CODIGO FDI CST 2588 - DICIEMBRE",
        "totalHonorarios_XML": "190000",
        "rutReceptorCompleto_XML": "651752426",
        "nombreReceptor_XML": "CORPORACION CFT DE PRUEBA",
    }
    base.update(extra)
    return base


class GlosaNanTest(unittest.TestCase):
    def test_celda_vacia_no_es_la_glosa_nan(self):
        fila = _fila(descripcionLinea_XML=float("nan"))
        self.assertEqual(glosa_xml_de_fila(fila), "")
        self.assertTrue(glosa_recibida_es_valida(fila))

    def test_texto_nan_tampoco(self):
        fila = _fila(descripcionLinea_XML="nan")
        self.assertEqual(glosa_xml_de_fila(fila), "")

    def test_lee_el_xml_si_la_columna_esta_vacia(self):
        import tempfile

        with tempfile.TemporaryDirectory() as carpeta:
            (Path(carpeta) / "bhe_1-1.xml").write_text(
                "<datos><prestacionServicios><item><descripcionLinea>"
                "CFTST CONVENIO LOS LAGOS CODIGO FDI CST 2588 - DICIEMBRE"
                "</descripcionLinea></item></prestacionServicios>"
                "<totalHonorarios>190000</totalHonorarios></datos>",
                encoding="utf-8",
            )
            fila = _fila(descripcionLinea_XML=float("nan"), archivo_xml="bhe_1-1.xml")
            self.assertIn("CST 2588", glosa_xml_de_fila(fila, carpeta))
            self.assertTrue(glosa_recibida_es_valida(fila, carpeta))


class ComparacionTest(unittest.TestCase):
    def test_glosa_equivalente_no_es_diferencia(self):
        self.assertEqual(comparar_boleta_con_solicitud(_fila()), [])

    def test_glosa_con_otro_mes(self):
        fila = _fila(descripcionLinea_XML="CFTST CONVENIO LOS LAGOS CODIGO FDI CST 2588 - NOVIEMBRE")
        items = comparar_boleta_con_solicitud(fila)
        self.assertEqual([i["campo"] for i in items], ["Glosa"])
        self.assertIn("NOVIEMBRE", items[0]["enviado"])
        self.assertEqual(items[0]["esperado"], GLOSA)
        self.assertIn("Noviembre", items[0]["explicacion"])
        self.assertIn("Diciembre", items[0]["explicacion"])
        self.assertNotIn("nan", items[0]["enviado"].lower())

    def test_monto_distinto(self):
        items = comparar_boleta_con_solicitud(_fila(totalHonorarios_XML="150000"))
        self.assertEqual([i["campo"] for i in items], ["Monto bruto"])
        self.assertEqual(items[0]["enviado"], "$150.000")
        self.assertEqual(items[0]["esperado"], "$190.000")

    def test_razon_social_distinta(self):
        items = comparar_boleta_con_solicitud(
            _fila(rutReceptorCompleto_XML="761111111", nombreReceptor_XML="OTRA INSTITUCION")
        )
        self.assertEqual([i["campo"] for i in items], ["Razón social a quien se emite"])
        self.assertIn("OTRA INSTITUCION", items[0]["enviado"])
        self.assertIn("65175242-6", items[0]["esperado"])

    def test_provisionado_faltante(self):
        fila = _fila(GLOSA=GLOSA + " PROVISIONADO")
        items = comparar_boleta_con_solicitud(fila)
        self.assertEqual(len(items), 1)
        self.assertIn("PROVISIONADO", items[0]["explicacion"])

    def test_resumen(self):
        items = comparar_boleta_con_solicitud(
            _fila(totalHonorarios_XML="1", descripcionLinea_XML="OTRA COSA")
        )
        self.assertEqual(resumen_diferencias(items), "la glosa y el monto")


class BoletaIncorrectaTest(unittest.TestCase):
    def _detalle(self, descarte: str) -> str:
        from stages.docente_mensajes import detalle_descartes_docente

        return detalle_descartes_docente(descarte, {"GLOSA": GLOSA, "CUS_TOT_HON": "100000"})

    def test_glosa_distinta_dice_que_envio_y_que_se_pedia(self):
        txt = self._detalle(
            "bhe_1-13.xml: glosa distinta entre solicitud y XML (boleta: «OTRA GLOSA DICIEMBRE»)"
        )
        self.assertIn("OTRA GLOSA DICIEMBRE", txt)
        self.assertIn(GLOSA, txt)
        self.assertIn("Su boleta dice", txt)
        self.assertIn("La solicitud pedía", txt)

    def test_rut_receptor_muestra_ambos_rut(self):
        txt = self._detalle(
            "bhe_1-13.xml: RUT receptor XML (761111111) distinto al RUT razón de esta línea (65175242-6)"
        )
        self.assertIn("76111111-1", txt)
        self.assertIn("65175242-6", txt)

    def test_rut_emisor_muestra_ambos_rut(self):
        txt = self._detalle("bhe_1-13.xml: RUT emisor XML (7399542) distinto al docente (7399543)")
        self.assertIn("7399542", txt)
        self.assertIn("7399543", txt)

    def test_motivo_completo_no_se_envuelve_ni_repite_punto(self):
        problema, _ = mail_ops.problema_desde_fila(
            {
                "Estado_Recepcion": "NO RECIBIDO",
                "Observaciones": "Recibimos boleta(s) suyas, pero ninguna por el monto de esta solicitud ($100.000 de CFT). Revise el monto y regenere.",
                "Observacion_Descartes": "• La boleta nº 12 por $192.000, pero esta solicitud es por $100.000.",
            }
        )
        self.assertNotIn("..", problema)
        self.assertFalse(problema.startswith("Detectamos un problema en la boleta: Recibimos"))
        self.assertTrue(problema.startswith("Recibimos"))

    def test_descartes_se_muestran_como_lista(self):
        html = email_templates.generar_cuerpo_recepcion_problema(
            nombre="Docente",
            mes="Diciembre",
            año=2026,
            problema="x",
            detalle_descartes="• Primera boleta revisada. • Segunda boleta revisada.",
        )
        self.assertEqual(html.count("<li style=\"margin-bottom: 6px;\">"), 2)


class CorreoTest(unittest.TestCase):
    def test_problema_nombra_lo_que_difiere(self):
        fila = _fila(descripcionLinea_XML="CFTST CONVENIO LOS LAGOS CODIGO FDI CST 2588 - NOVIEMBRE")
        problema, _ = mail_ops.problema_desde_fila(fila)
        self.assertIn("boleta n° 666", problema)
        self.assertIn("la glosa", problema)
        self.assertIn("anularla", problema)
        self.assertNotIn("nan", problema.lower())

    def test_cuerpo_muestra_enviado_y_esperado(self):
        fila = _fila(descripcionLinea_XML="CFTST CONVENIO LOS LAGOS CODIGO FDI CST 2588 - NOVIEMBRE")
        html = email_templates.generar_cuerpo_recepcion_problema(
            nombre="Docente de Prueba",
            mes="Diciembre",
            año=2026,
            problema="x",
            comparacion=mail_ops.comparacion_desde_fila(fila),
        )
        self.assertIn("Lo que usted envió", html)
        self.assertIn("Lo que esperábamos", html)
        self.assertIn("NOVIEMBRE", html)
        self.assertIn(GLOSA, html)

    def test_cuerpo_escapa_html(self):
        html = email_templates.generar_cuerpo_recepcion_problema(
            nombre="Docente",
            mes="Diciembre",
            año=2026,
            problema="x",
            comparacion=[
                {"campo": "Glosa", "enviado": "<b>&</b>", "esperado": "ok", "explicacion": "e"}
            ],
        )
        self.assertIn("&lt;b&gt;&amp;&lt;/b&gt;", html)

    def test_sin_comparacion_el_correo_sigue_igual(self):
        html = email_templates.generar_cuerpo_recepcion_problema(
            nombre="Docente", mes="Diciembre", año=2026, problema="x"
        )
        self.assertNotIn("Lo que usted envió", html)


if __name__ == "__main__":
    unittest.main()
