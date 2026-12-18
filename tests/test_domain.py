"""Tests de caracterización de lib/domain: fijan los resultados que ya daban las copias previas."""
from __future__ import annotations

import math

import pytest
from domain import cells, glosa, institutions, money, periods, rut

NAN = float("nan")


# --- cells -------------------------------------------------------------------

@pytest.mark.parametrize(
    ("valor", "esperado"),
    [(None, ""), (NAN, ""), ("nan", ""), (" None ", ""), ("NaT", ""), ("  hola ", "hola"), (0, "0"), (12.5, "12.5")],
)
def test_texto_celda(valor, esperado):
    assert cells.texto_celda(valor) == esperado


@pytest.mark.parametrize(("valor", "esperado"), [("123.0", "123"), (123.0, "123"), ("-5.0", "-5"), ("1.5", "1.5"), (None, "")])
def test_texto_entero(valor, esperado):
    assert cells.texto_entero(valor) == esperado


def test_texto_celda_nat_de_pandas():
    import pandas as pd

    assert cells.texto_celda(pd.NaT) == ""
    assert cells.es_vacia(pd.NA)


# --- rut ---------------------------------------------------------------------

@pytest.mark.parametrize(
    ("valor", "limpio", "digitos", "separado"),
    [
        ("12.345.678-k", "12345678K", "12345678", ("12345678", "K")),
        ("7819594-0", "78195940", "78195940", ("7819594", "0")),
        ("\u00a065175242-6 ", "651752426", "651752426", ("65175242", "6")),
        ("", "", "", ("", "")),
        (None, "", "", ("", "")),
    ],
)
def test_rut_limpiar_digitos_separar(valor, limpio, digitos, separado):
    assert rut.limpiar(valor) == limpio
    assert rut.solo_digitos(valor) == digitos
    assert rut.separar(valor) == separado


@pytest.mark.parametrize(
    ("valor", "esperado"),
    [("07819594-0", "7819594"), ("78195940", "7819594"), ("12.345.678-K", "12345678"), ("5", "5"), (None, ""), ("nan", "")],
)
def test_rut_cuerpo(valor, esperado):
    assert rut.cuerpo(valor) == esperado


@pytest.mark.parametrize(
    ("valor", "esperado"),
    [("7819594-0", "7819594"), ("78195940", "7819594"), ("1234567", "1234567"), ("NAN", ""), ("012345678", "01234567")],
)
def test_rut_cuerpo_emplid(valor, esperado):
    assert rut.cuerpo_emplid(valor) == esperado


@pytest.mark.parametrize(
    ("valor", "normal", "guion"),
    [("07.819.594-0", "78195940", "7819594-0"), ("12345678k", "12345678K", "12345678-K"), ("x", "", "x")],
)
def test_rut_con_k_y_guion(valor, normal, guion):
    assert rut.normalizado_con_k(valor) == normal
    assert rut.con_guion(valor) == guion


@pytest.mark.parametrize(("valor", "esperado"), [("651752396", "65.175.239-6"), ("7819594-0", "7.819.594-0")])
def test_rut_con_puntos(valor, esperado):
    assert rut.con_puntos(valor) == esperado


@pytest.mark.parametrize(("valor", "esperado"), [("12.345.678-9", "123456789"), ("123456789.0", "123456789"), ("", None)])
def test_rut_compacto(valor, esperado):
    assert rut.compacto(valor) == esperado


@pytest.mark.parametrize(
    ("valor", "esperado"),
    [
        ("7819594-0", ["7819594", "78195940"]),
        ("78195940", ["78195940", "7819594"]),
        ("07819594", ["07819594", "7819594", "0781959", "781959"]),
        ("", []),
    ],
)
def test_rut_variantes_prefijo_archivo(valor, esperado):
    assert rut.variantes_prefijo_archivo(valor) == esperado


# --- money -------------------------------------------------------------------

@pytest.mark.parametrize(
    ("valor", "esperado"),
    [
        ("206.000", 206000.0),
        ("$206.000.-", 206000.0),
        ("1.234,5", 1234.5),
        ("1,234,567", 1234567.0),
        ("542.4", 542.4),
        ("108000.0", 108000.0),
        (108000, 108000.0),
        ("", None),
        (NAN, None),
        ("abc", None),
    ],
)
def test_parse_monto_cl(valor, esperado):
    assert money.parse_monto_cl(valor) == esperado


@pytest.mark.parametrize(
    ("valor", "esperado"),
    [("206.000", "$206.000"), (206000, "$206.000"), ("108000.0", "$108.000"), ("1234.5", "$1.234"), ("abc", "abc")],
)
def test_format_monto_cl(valor, esperado):
    assert money.format_monto_cl(valor) == esperado


def test_format_monto_cl_sufijo_y_vacio():
    assert money.format_monto_cl("101916", sufijo=True) == "$101.916.-"
    assert money.format_monto_cl(None, vacio="N/A") == "N/A"


@pytest.mark.parametrize(
    ("valor", "esperado"),
    [
        (108.0, 108000),
        (91.53, 91530),
        (542.4, 542400),
        (339, 339000),
        (108000, 108000),
        ("108.000", 108000),
        ("1.234.567", 1234567),
        ("91,53", 91530),
        ("$ 1.234,56", 1235),
        ("", 0),
        (NAN, 0),
        (True, 1),
    ],
)
def test_liquido_a_pesos(valor, esperado):
    assert money.liquido_a_pesos(valor) == esperado


def test_umbral_liquido_explicito():
    assert money.UMBRAL_LIQUIDO_EN_MILES == 1000
    assert money.liquido_a_pesos(999.999) == 999999
    assert money.liquido_a_pesos(1000.0) == 1000


@pytest.mark.parametrize(
    ("valor", "esperado", "conservando"),
    [("330.0", "330", "330"), (330, "330", "330"), ("N° 330", "330", "330"), ("abc", "", "abc"), (NAN, "", ""), ("", "", "")],
)
def test_folio(valor, esperado, conservando):
    assert money.folio(valor) == esperado
    assert money.folio(valor, conservar_texto=True) == conservando


@pytest.mark.parametrize(
    ("nombre", "esperado"),
    [("bhe_123-330.xml", "330"), ("bhe_123_330.pdf", "330"), ("documento.pdf", "documento")],
)
def test_folio_desde_archivo(nombre, esperado):
    assert money.folio_desde_archivo(nombre) == esperado


@pytest.mark.parametrize(
    ("valor", "esperado"),
    [(55100000000.0, "55100000000"), ("5.51E+10", "55100000000"), ("00123", "00123"), ("12-34 56", "123456"), ("123.0", "123"), (NAN, "")],
)
def test_cuenta_bancaria(valor, esperado):
    assert money.cuenta_bancaria(valor) == esperado


@pytest.mark.parametrize(
    ("valor", "esperado"),
    [("00123", "00123"), ("123.0", "123"), (123.0, "123"), ("12-34", "12-34"), ("1 234,0", "1234"), (NAN, "")],
)
def test_cuenta_para_clave(valor, esperado):
    assert money.cuenta_para_clave(valor) == esperado


# --- glosa -------------------------------------------------------------------

@pytest.mark.parametrize(
    ("solicitada", "boleta", "esperado"),
    [
        ("IPST Convenio los lagos Código FDI IST2588-JULIO", "IPST Convenio los lagos Codigo FDI IST2588 - JULIO", "exacta"),
        ("IPST Convenio los lagos Código FDI IST2588-JULIO", "Convenio los lagos Código FDI IST2588-JULIO", "prefijo_omitido"),
        ("IPST Convenio los lagos Código FDI IST2588-JULIO", "CFTST Convenio los lagos Código FDI IST2588-JULIO", "distinta"),
        ("IPST Convenio los lagos Código FDI IST2588-JULIO", "IPST Convenio los lagos Código FDI IST2588-JUNIO", "distinta"),
        ("Honorarios JULIO 2026", "Honorarios JULIO", "exacta"),
        ("Honorarios", "", "exacta"),
    ],
)
def test_glosa_clasificar(solicitada, boleta, esperado):
    assert glosa.clasificar_coincidencia(solicitada, boleta) == esperado
    assert glosa.coinciden(solicitada, boleta) == (esperado != "distinta")


@pytest.mark.parametrize(
    ("texto", "tolerante", "literal"),
    [("Provisionado", True, True), ("provisonado julio", True, False), ("PROVS", True, False), ("Honorarios", False, False), (None, False, False)],
)
def test_provisionado(texto, tolerante, literal):
    assert glosa.es_provisionado(texto) is tolerante
    assert glosa.contiene_provisionado_literal(texto) is literal


# --- institutions ------------------------------------------------------------

@pytest.mark.parametrize(
    ("location", "tipo", "informe"),
    [(114, "CFT", "CFT"), ("508.0", "IP", "IPS"), ("508", "IP", "IPS"), (999, None, ""), ("", None, ""), (NAN, None, "")],
)
def test_instituciones_por_location(location, tipo, informe):
    assert institutions.tipo_por_location(location) == tipo
    assert institutions.etiqueta_informe(location) == informe


def test_catalogo_instituciones():
    assert institutions.CFT.rut_razon == "65175242-6"
    assert institutions.IP.rut_razon == "65175239-6"
    assert institutions.IP.glosa("julio") == "IPST Convenio los lagos Código FDI IST2588-JULIO"
    assert institutions.CFT.glosa("Julio") == "CFTST Convenio los Lagos Código FDI CST2588-JULIO"
    assert institutions.tipo_por_rut_razon("65.175.242-6") == "CFT"
    assert institutions.tipo_por_rut_razon("651752396") == "IP"
    assert institutions.tipo_por_rut_razon("1-9") is None


# --- periods -----------------------------------------------------------------

@pytest.mark.parametrize(
    ("mes", "nombre", "numero"),
    [("diciembre", "Diciembre", 12), (" Setiembre", "Septiembre", 9), ("3", "Marzo", 3), ("13", None, 0), ("", None, 0), (None, None, 0)],
)
def test_normalizar_mes(mes, nombre, numero):
    assert periods.normalizar_mes(mes) == nombre
    assert periods.mes_numero(mes) == numero


def test_mes_anterior_y_etiquetas(tmp_path):
    assert periods.mes_anterior("Enero", 2026) == ("Diciembre", 2025)
    assert periods.mes_anterior("julio", 2026) == ("Junio", 2026)
    assert periods.mes_anterior("x", 2026) is None
    assert periods.etiqueta_periodo(2026, "diciembre") == "2026-Diciembre"
    assert periods.leer_etiqueta("Diciembre 2026") == (2026, "Diciembre")
    assert periods.ruta_mes(str(tmp_path), 2026, " Diciembre ") == str(tmp_path / "2026" / "Diciembre")


def test_meses_igual_a_config():
    import config

    assert periods.MESES == config.MESES_ES


def test_db_period_label_reexporta_domain():
    from db import period_label

    assert period_label.normalizar_mes is periods.normalizar_mes
    assert not math.isnan(periods.mes_numero("Mayo"))


@pytest.mark.parametrize(
    "valor, esperado",
    [
        ("12.345.678-9", "12345678-9"),
        ("0012345678k", "12345678-K"),
        (" 1 2345678-9 ", "12345678-9"),
        ("nan", ""),
        (None, ""),
        ("5", "5"),
        ("000-1", "0-1"),
    ],
)
def test_rut_clave_pago(valor, esperado):
    assert rut.clave_pago(valor) == esperado
