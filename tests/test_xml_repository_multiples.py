"""Docentes con varias boletas el mismo mes: cada XML va a su boleta."""
from __future__ import annotations

import sys
import unittest
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "lib"))

from db import xml_repository  # noqa: E402


class _Resultado:
    def __init__(self, valor):
        self._valor = valor

    def scalar_one_or_none(self):
        return self._valor


class _Sesion:
    """Devuelve el XML ya guardado de cada boleta, si existe."""

    def __init__(self, xml_por_boleta: dict[int, str]):
        self._xml = xml_por_boleta
        self._ultima = None

    def execute(self, stmt):
        boleta_id = stmt.whereclause.right.value
        numero = self._xml.get(boleta_id)
        if numero is None:
            return _Resultado(None)
        return _Resultado(SimpleNamespace(numero_boleta=numero))


def _boleta(id_, monto, archivo="", rut_razon="1-9"):
    return SimpleNamespace(
        id=id_,
        monto_bruto=Decimal(str(monto)),
        rut_razon=rut_razon,
        solicitud_row={"archivo_xml": archivo} if archivo else {},
    )


class ElegirBoletaTest(unittest.TestCase):
    def test_una_sola_candidata(self):
        b = _boleta(1, 100000)
        elegida = xml_repository._elegir_entre_candidatas(
            _Sesion({}), [b], monto_bruto=1, rut_razon=None, archivo_xml=None, numero_boleta=None
        )
        self.assertIs(elegida, b)

    def test_varias_se_distinguen_por_archivo(self):
        a = _boleta(1, 100000, "bhe_1-10.xml")
        b = _boleta(2, 100000, "bhe_1-11.xml")
        elegida = xml_repository._elegir_entre_candidatas(
            _Sesion({}), [a, b], monto_bruto=100000, rut_razon="1-9",
            archivo_xml="bhe_1-11.xml", numero_boleta="11",
        )
        self.assertIs(elegida, b)

    def test_varias_se_distinguen_por_monto(self):
        a = _boleta(1, 100000)
        b = _boleta(2, 250000)
        elegida = xml_repository._elegir_entre_candidatas(
            _Sesion({}), [a, b], monto_bruto=250000, rut_razon="1-9",
            archivo_xml=None, numero_boleta="7",
        )
        self.assertIs(elegida, b)

    def test_mismo_monto_usa_la_que_aun_no_tiene_xml(self):
        a = _boleta(1, 96000)
        b = _boleta(2, 96000)
        elegida = xml_repository._elegir_entre_candidatas(
            _Sesion({1: "154"}), [a, b], monto_bruto=96000, rut_razon="1-9",
            archivo_xml=None, numero_boleta="155",
        )
        self.assertIs(elegida, b)

    def test_mismo_numero_actualiza_su_boleta(self):
        a = _boleta(1, 96000)
        b = _boleta(2, 96000)
        elegida = xml_repository._elegir_entre_candidatas(
            _Sesion({1: "154", 2: "155"}), [a, b], monto_bruto=96000, rut_razon="1-9",
            archivo_xml=None, numero_boleta="155",
        )
        self.assertIs(elegida, b)

    def test_sin_forma_de_elegir_no_adivina(self):
        a = _boleta(1, 96000)
        b = _boleta(2, 96000)
        elegida = xml_repository._elegir_entre_candidatas(
            _Sesion({1: "154", 2: "155"}), [a, b], monto_bruto=96000, rut_razon="1-9",
            archivo_xml=None, numero_boleta="156",
        )
        self.assertIsNone(elegida)


if __name__ == "__main__":
    unittest.main()
