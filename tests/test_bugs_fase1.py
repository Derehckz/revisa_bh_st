"""Regresiones de los bugs puntuales de la fase 1 de la auditoría."""
from __future__ import annotations

import os
from pathlib import Path

import pandas as pd
import pytest

_REPO = Path(__file__).resolve().parents[1]




def test_separar_rut_dv_devuelve_tupla_plana():
    from stages.stage3.revision_core import separar_rut_dv

    assert separar_rut_dv("12345678-5") == ("12345678", "5")
    assert separar_rut_dv("") == ("", "")
    assert separar_rut_dv("5") == ("", "")


@pytest.mark.parametrize("valor", [None, "", float("nan"), "abc"])
def test_monto_vacio_no_coincide_con_ningun_xml(valor):
    from stages.stage3.revision_core import monto_excel_fila, montos_coinciden

    monto = monto_excel_fila(valor)
    assert monto is None
    assert not montos_coinciden(monto, 100000.0)


def test_monto_valido_respeta_margen():
    from stages.stage3.revision_core import monto_excel_fila, montos_coinciden

    assert montos_coinciden(monto_excel_fila("100000"), 100000.5)
    assert not montos_coinciden(monto_excel_fila(100000), 100002.0)


def test_validacion_excel_con_monto_nan_deja_observacion():
    from stages.stage3.revision_core import comparar_datos

    fila = pd.Series({"RUT RAZON": "76000000-0", "CUS_TOT_HON": float("nan")})
    datos = {"rutReceptor": "76000000", "dvReceptor": "0", "totalHonorarios": 50000.0}
    obs = comparar_datos(fila, datos)
    assert any("totalHonorarios" in o for o in obs)


def test_etapa8_categoria_palabra_completa_y_rut_exacto():
    from stages.stage8 import core as mod

    assert mod.categoria_literal("IP") == "IP"
    assert mod.categoria_literal("Instituto IP Santo Tomás") == "IP"
    assert mod.categoria_literal("CFT") == "CFT"
    assert mod.categoria_literal("IPS") is None
    assert mod.categoria_literal("RECIPIENTE") is None

    assert mod.rut_de_archivo("bhe_12345678-511.pdf") == "12345678"
    assert mod.rut_de_archivo("BHE_12.345.678_9.xml") == "12345678"
    assert mod.rut_de_archivo("bhe_112345678-1.pdf") != "12345678"
    assert mod.rut_de_archivo("otro_12345678.pdf") == ""


def test_map_csv_relativo_cuelga_de_bh_raiz(bh_raiz_tmp):
    from stages.context import ruta_en_raiz

    assert ruta_en_raiz("2026/Diciembre/map.csv") == os.path.join(
        bh_raiz_tmp, "2026", "Diciembre", "map.csv"
    )


def test_rutas_paso0_confinadas(bh_raiz_tmp):
    import stage_commands

    rutas = stage_commands.rutas_paso0(
        2026,
        "diciembre",
        maestro_file="../../secreto/maestro.xlsx",
        bd_file="/etc/BD-DOCENTES.xlsx",
        output_file="../fuera.txt",
    )
    month_dir = os.path.join(bh_raiz_tmp, "2026", "Diciembre")
    assert rutas["maestro"] == os.path.join(month_dir, "maestro.xlsx")
    assert rutas["bd"] == os.path.join(bh_raiz_tmp, "BD-DOCENTES.xlsx")
    assert rutas["salida"] == os.path.join(month_dir, "Solicitud.xlsx")

    with pytest.raises(ValueError):
        stage_commands.rutas_paso0(2026, "../x", maestro_file="m.xlsx")
    with pytest.raises(ValueError):
        stage_commands.rutas_paso0(2026, "Diciembre", maestro_file="..")


def test_paso0_ruta_maestro_sin_mes_es_error_claro():
    from interaction.auto_adapter import AutoAdapter
    from stages.context import Stage0Context
    from stages.stage0.service import resolver_ruta_maestro

    ctx = Stage0Context(ruta_maestro="/tmp/maestro.xlsx")
    with pytest.raises(ValueError, match="--mes"):
        resolver_ruta_maestro(ctx, AutoAdapter())


def test_paso0_no_interactivo_nunca_elige_solicitud(tmp_path, monkeypatch):
    from interaction.auto_adapter import AutoAdapter
    from stages.stage0 import core

    ui = AutoAdapter()
    (tmp_path / "Solicitud.xlsx").write_bytes(b"")
    with pytest.raises(ValueError):
        core.seleccionar_archivo_excel_en_carpeta(str(tmp_path), "x", ui, interactivo=False)

    (tmp_path / "Maestro Diciembre.xlsx").write_bytes(b"")
    elegido = core.seleccionar_archivo_excel_en_carpeta(str(tmp_path), "x", ui, interactivo=False)
    assert elegido == "Maestro Diciembre.xlsx"


@pytest.mark.parametrize(
    ("status", "esperado"),
    [("ready", True), ("missing", False), ("pending", None), ("error", None)],
)
def test_sent_has_message_distingue_ausencia(monkeypatch, status, esperado):
    import outlook_mac

    monkeypatch.setattr(outlook_mac, "sent_message_status", lambda *a, **k: status)
    assert outlook_mac.sent_has_message("asunto", "a@b.cl") is esperado


def test_pegado_html_sin_lxml_da_mensaje_claro(monkeypatch):
    import pagos_import

    def _sin_lxml(*_a, **_k):
        raise ImportError("lxml not found")

    monkeypatch.setattr(pagos_import.pd, "read_html", _sin_lxml)
    with pytest.raises(ValueError, match="lxml"):
        pagos_import.dataframe_from_paste("<table><tr><td>a</td></tr></table>")


def test_period_status_normaliza_mes(monkeypatch):
    import period_policy

    vistos: list[str] = []

    class _Res:
        def scalar_one_or_none(self):
            return "ABIERTO"

    class _Session:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def execute(self, stmt):
            vistos.append(str(stmt.compile(compile_kwargs={"literal_binds": True})))
            return _Res()

    monkeypatch.setattr(period_policy, "SessionLocal", lambda: _Session())
    assert period_policy.get_period_status(2026, " diciembre ") == "ABIERTO"
    assert "'Diciembre'" in vistos[0]


def test_docente_mensajes_format_monto_miles_con_punto():
    from stages import docente_mensajes

    assert docente_mensajes.format_monto_cl("206.000") == "$206.000"
    assert docente_mensajes.format_monto_cl(206000.0) == "$206.000"
    assert docente_mensajes.format_monto_cl(None) == "N/A"
