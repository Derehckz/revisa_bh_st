"""Docentes con varias boletas el mismo mes: cada XML va a su boleta."""
from __future__ import annotations

import unittest
from decimal import Decimal
from types import SimpleNamespace

from db.boleta_repository import elegir_boleta


def _elegir(xml_por_boleta, candidatas, *, monto_bruto, rut_razon, archivo_xml, numero_boleta):
    return elegir_boleta(
        candidatas,
        rut_razon=rut_razon,
        monto=Decimal(str(monto_bruto)),
        para_xml=True,
        numero_boleta=numero_boleta,
        archivo_xml=archivo_xml,
        numero_xml_de=lambda b: xml_por_boleta.get(b.id),
    )


def _boleta(id_, monto, archivo="", rut_razon="1-9"):
    return SimpleNamespace(
        id=id_,
        monto_bruto=Decimal(str(monto)),
        rut_razon=rut_razon,
        glosa="",
        boleta_key="",
        solicitud_row={"archivo_xml": archivo} if archivo else {},
    )


class ElegirBoletaTest(unittest.TestCase):
    def test_una_sola_candidata(self):
        b = _boleta(1, 100000)
        elegida = _elegir(
            ({}), [b], monto_bruto=1, rut_razon=None, archivo_xml=None, numero_boleta=None
        )
        self.assertIs(elegida, b)

    def test_varias_se_distinguen_por_archivo(self):
        a = _boleta(1, 100000, "bhe_1-10.xml")
        b = _boleta(2, 100000, "bhe_1-11.xml")
        elegida = _elegir(
            ({}), [a, b], monto_bruto=100000, rut_razon="1-9",
            archivo_xml="bhe_1-11.xml", numero_boleta="11",
        )
        self.assertIs(elegida, b)

    def test_varias_se_distinguen_por_monto(self):
        a = _boleta(1, 100000)
        b = _boleta(2, 250000)
        elegida = _elegir(
            ({}), [a, b], monto_bruto=250000, rut_razon="1-9",
            archivo_xml=None, numero_boleta="7",
        )
        self.assertIs(elegida, b)

    def test_mismo_monto_usa_la_que_aun_no_tiene_xml(self):
        a = _boleta(1, 96000)
        b = _boleta(2, 96000)
        elegida = _elegir(
            ({1: "154"}), [a, b], monto_bruto=96000, rut_razon="1-9",
            archivo_xml=None, numero_boleta="155",
        )
        self.assertIs(elegida, b)

    def test_mismo_numero_actualiza_su_boleta(self):
        a = _boleta(1, 96000)
        b = _boleta(2, 96000)
        elegida = _elegir(
            ({1: "154", 2: "155"}), [a, b], monto_bruto=96000, rut_razon="1-9",
            archivo_xml=None, numero_boleta="155",
        )
        self.assertIs(elegida, b)

    def test_sin_forma_de_elegir_no_adivina(self):
        a = _boleta(1, 96000)
        b = _boleta(2, 96000)
        elegida = _elegir(
            ({1: "154", 2: "155"}), [a, b], monto_bruto=96000, rut_razon="1-9",
            archivo_xml=None, numero_boleta="156",
        )
        self.assertIsNone(elegida)


if __name__ == "__main__":
    unittest.main()
