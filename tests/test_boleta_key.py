"""Clave de boleta: IP/CFT y PROVISIONADO no deben colapsar."""
from __future__ import annotations

from decimal import Decimal
from types import SimpleNamespace

from db.boleta_repository import elegir_boleta
from db.key_builder import build_boleta_key


def test_provisionado_key_differs_from_normal_same_monto():
    base = {
        "EMPLID": "17255004-5",
        "CUS_TOT_HON": 30000,
        "RUT RAZON": "65175239-6",
        "GLOSA": "IPST Convenio los lagos Código FDI IST2588-AGOSTO",
    }
    k_normal = build_boleta_key(base)
    k_prov = build_boleta_key({**base, "GLOSA": base["GLOSA"] + " - PROVISIONADO"})
    assert k_normal != k_prov
    assert "|P|0" in k_normal
    assert "|P|1" in k_prov


def test_ip_cft_keys_differ():
    base = {"EMPLID": "8530103-9", "CUS_TOT_HON": 100, "GLOSA": "x"}
    k_cft = build_boleta_key({**base, "RUT RAZON": "65175242-6"})
    k_ip = build_boleta_key({**base, "RUT RAZON": "65175239-6"})
    assert k_cft != k_ip


def test_select_does_not_reuse_only_row_of_other_institution():
    existing = SimpleNamespace(
        rut_razon="65175239-6",
        glosa="IPST …",
        monto_bruto=Decimal("30000"),
        boleta_key="17255004-5|MTO|30000|RR|65175239-6",
    )
    found = elegir_boleta(
        [existing],
        rut_razon="65175242-6",
        monto=Decimal("90000"),
        glosa="CFT - PROVISIONADO",
    )
    assert found is None


def test_select_does_not_reuse_normal_row_for_provisionado_same_monto():
    existing = SimpleNamespace(
        rut_razon="65175239-6",
        glosa="IPST Convenio AGOSTO",
        monto_bruto=Decimal("30000"),
        boleta_key="x|P|0",
    )
    found = elegir_boleta(
        [existing],
        rut_razon="65175239-6",
        monto=Decimal("30000"),
        glosa="IPST Convenio AGOSTO - PROVISIONADO",
    )
    assert found is None


def test_select_matches_same_identity():
    existing = SimpleNamespace(
        rut_razon="65175239-6",
        glosa="IPST … - PROVISIONADO",
        monto_bruto=Decimal("30000"),
        boleta_key="x|P|1",
    )
    found = elegir_boleta(
        [existing],
        rut_razon="65175239-6",
        monto=Decimal("30000"),
        glosa="IPST Convenio AGOSTO - PROVISIONADO",
    )
    assert found is existing


def _b(id_, monto, *, glosa="IPST", rut_razon="65175239-6", key=""):
    return SimpleNamespace(
        id=id_, rut_razon=rut_razon, glosa=glosa, monto_bruto=Decimal(str(monto)) if monto is not None else None,
        boleta_key=key, solicitud_row={},
    )


def test_elegir_clave_idx_cambia_a_xml_es_la_misma():
    a = _b(1, 100, key="1-9|IDX|3")
    assert elegir_boleta([a, _b(2, 100)], boleta_key="1-9|IDX|7", monto=Decimal("100"), glosa="IPST") is a


def test_elegir_monto_repetido_prefiere_unica_mto():
    a = _b(1, 100, key="1-9|NB|5|RR|x")
    b = _b(2, 100, key="1-9|MTO|100|RR|x")
    assert elegir_boleta([a, b], boleta_key="1-9|NB|9|RR|x", monto=Decimal("100"), glosa="IPST") is b


def test_elegir_numeros_distintos_no_son_la_misma():
    a = _b(1, 100, key="1-9|NB|5|RR|x")
    assert elegir_boleta([a], boleta_key="1-9|NB|6|RR|x", monto=Decimal("100"), glosa="IPST") is None


def test_elegir_unica_sin_monto_previo():
    a = _b(1, None)
    assert elegir_boleta([a], monto=Decimal("100"), glosa="IPST") is a


def test_elegir_no_adivina_entre_dos_mto_iguales():
    a = _b(1, 100, key="k1|MTO|100")
    b = _b(2, 100, key="k2|MTO|100")
    assert elegir_boleta([a, b], monto=Decimal("100"), glosa="IPST") is None


def test_debe_reemplazar_clave_solo_sube_de_mto():
    from db.boleta_repository import debe_reemplazar_clave

    assert debe_reemplazar_clave(None, "x|NB|1")
    assert debe_reemplazar_clave("x|MTO|1", "x|XML|a")
    assert not debe_reemplazar_clave("x|NB|1", "x|MTO|1")
    assert not debe_reemplazar_clave("x|NB|1", "")
