"""Etapas 0, 6, 8, 9 y 10 sobre InteractionPort: contextos, cancelación y efectos en disco."""
from __future__ import annotations

import os
from unittest.mock import patch

import pandas as pd
import pytest
from interaction.auto_adapter import AutoAdapter
from stages.context import Stage0Context, Stage6Context, Stage8Context, Stage9Context, Stage10Context
from stages.exit_codes import EXIT_CANCELLED, EXIT_OK, exit_code


class _UI(AutoAdapter):
    def __init__(self, **kw):
        super().__init__(**kw)
        self.events: list[tuple[str, dict]] = []
        self.logs: list[str] = []

    def emit(self, event_type, payload):
        self.events.append((event_type, payload))

    def log(self, message, *, level="info"):
        self.logs.append(message)

    def table(self, title, rows):
        pass

    def progress(self, current, total, *, label=""):
        self.events.append(("progress", {"current": current, "total": total}))


def _mes(raiz: str) -> str:
    ruta = os.path.join(raiz, "2026", "Julio")
    os.makedirs(ruta, exist_ok=True)
    return ruta


def _solicitud(ruta_mes: str, filas: list[dict], hoja: str = "Solicitud") -> str:
    path = os.path.join(ruta_mes, "Solicitud.xlsx")
    with pd.ExcelWriter(path, engine="openpyxl") as w:
        pd.DataFrame(filas).to_excel(w, index=False, sheet_name=hoja)
    return path


def test_contextos_desde_api():
    ctx8 = Stage8Context.from_api_params({"year": 2026, "month": "Julio", "map_csv": "2026/Julio/m.csv", "mover": 1})
    assert ctx8.supervised and ctx8.mover and ctx8.map_csv.endswith(os.path.join("2026", "Julio", "m.csv"))
    ctx10 = Stage10Context.from_api_params({"year": 2026, "month": "Julio", "dry_run": True, "institucion": "IP"})
    assert ctx10.dry_run and ctx10.institucion == "IP" and ctx10.mark and ctx10.processes >= 1
    assert Stage6Context.from_api_params({"year": 2026, "month": "Julio"}).publicar is True
    assert Stage9Context.from_api_params({"year": 2026, "month": "Julio", "agrupar_archivos": True}).agrupar_archivos
    ctx0 = Stage0Context.from_api_params({"year": 2026, "month": "Julio", "maestro_file": "m.xlsx"})
    assert ctx0.interactivo and ctx0.year == "2026" and ctx0.archivos_api["maestro_file"] == "m.xlsx"


def test_contextos_desde_cli():
    import argparse

    args = argparse.Namespace(year="2026", month="Julio", sheet=None, agrupar_archivos=True, yes=True)
    ctx = Stage9Context.from_args(args)
    assert ctx.year == "2026" and ctx.agrupar_archivos and not ctx.supervised
    assert Stage6Context.from_args(args).publicar is False


def test_confirm_option_no_se_acepta_sola():
    """Con --yes se aceptan las confirmaciones para continuar, no las opciones (mover, dry-run)."""
    ui = AutoAdapter(auto_accept_confirm=True)
    assert ui.confirm_yes_no("Continuar", "¿Continuar?") is True
    assert ui.confirm_option("Mover", "¿Mover?") is False
    assert ui.confirm_option("Mover", "¿Mover?", default=True) is True


def test_paso9_cancelado_no_crea_carpetas(bh_raiz_tmp):
    from stages.stage9.service import Stage9Service

    ruta_mes = _mes(bh_raiz_tmp)
    _solicitud(ruta_mes, [{"RUT": "11111111-1", "Nombre Docente": "Ana", "LOCATION": "508"}], "Resumen Boletas")
    out = Stage9Service().run(Stage9Context(year="2026", month="Julio"), _UI())
    assert exit_code(out) == EXIT_CANCELLED
    assert not os.path.exists(os.path.join(ruta_mes, "IP"))


def test_paso9_crea_carpeta_por_docente(bh_raiz_tmp):
    from stages.stage9.service import Stage9Service

    ruta_mes = _mes(bh_raiz_tmp)
    _solicitud(
        ruta_mes,
        [
            {"RUT": "11111111-1", "Nombre Docente": "Ana", "LOCATION": "508"},
            {"RUT": "11111111-1", "Nombre Docente": "Ana", "LOCATION": "508"},
            {"RUT": "22222222-2", "Nombre Docente": "Luis", "LOCATION": "114"},
        ],
        "Resumen Boletas",
    )
    ui = _UI(auto_accept_confirm=True)
    out = Stage9Service().run(Stage9Context(year="2026", month="Julio", supervised=True), ui)
    assert exit_code(out) == EXIT_OK and out["docentes"] == 2
    assert os.path.isdir(os.path.join(ruta_mes, "IP", "111111111_Ana"))
    assert os.path.isdir(os.path.join(ruta_mes, "CFT", "222222222_Luis"))
    assert ("progress", {"current": 2, "total": 2}) in ui.events
    assert any(f.startswith("duplicados_agrupa_") for f in os.listdir(os.path.join(ruta_mes, "logs_agrupa")))


def test_paso8_con_yes_copia_sin_mover(bh_raiz_tmp):
    from stages.stage8.service import Stage8Service

    ruta_mes = _mes(bh_raiz_tmp)
    _solicitud(ruta_mes, [{"RUT_SIN_DV": "11111111", "NOMBRE RAZON": "Instituto Profesional Santo Tomás"}])
    with open(os.path.join(ruta_mes, "bhe_11111111-1_7.pdf"), "wb") as f:
        f.write(b"%PDF")
    out = Stage8Service().run(Stage8Context(year="2026", month="Julio"), _UI(auto_accept_confirm=True))
    assert exit_code(out) == EXIT_OK and out["archivos"] == 1
    assert os.path.isfile(os.path.join(ruta_mes, "IP", "bhe_11111111-1_7.pdf"))
    assert os.path.isfile(os.path.join(ruta_mes, "bhe_11111111-1_7.pdf"))


def test_paso10_emite_progreso_por_carpeta(bh_raiz_tmp):
    from stages.stage10.service import Stage10Service

    ruta_mes = _mes(bh_raiz_tmp)
    for d in ("IP/1_Ana", "CFT/2_Luis"):
        os.makedirs(os.path.join(ruta_mes, d))
    ui = _UI(auto_accept_confirm=True)
    out = Stage10Service().run(Stage10Context(year="2026", month="Julio", processes=1, mark=False), ui)
    assert exit_code(out) == EXIT_OK and out["carpetas"] == 2
    folder = [p for name, p in ui.events if name == "folder.progress"]
    assert folder == [{"current": 1, "total": 2}, {"current": 2, "total": 2}]
    assert os.path.isfile(os.path.join(ruta_mes, "revision_carpetas.xlsx"))


def test_paso6_cancelado_no_publica_informe(bh_raiz_tmp):
    from stages.stage6.service import Stage6Service

    _solicitud(_mes(bh_raiz_tmp), [{"EMPLID": "1-9"}])
    ui = _UI()
    with patch("contabilidad_validation.reset_contabilidad_after_informe") as reset:
        out = Stage6Service().run(Stage6Context(year="2026", month="Julio", publicar=True), ui)
    assert out.get("cancelled") is True
    assert not any(name == "report.ready" for name, _ in ui.events)
    reset.assert_not_called()


@pytest.mark.parametrize("publicar", [True, False])
def test_paso6_escribe_resumen_y_publica_solo_en_web(bh_raiz_tmp, publicar):
    from stages.stage6 import core
    from stages.stage6.service import Stage6Service

    ruta_mes = _mes(bh_raiz_tmp)
    path = _solicitud(ruta_mes, [{"EMPLID": "11111111-1", "NAME": "Ana", "LOCATION": 508, "numeroBoleta_XML": 7}])
    ui = _UI(auto_accept_confirm=True)
    with (
        patch("stages.stage6.service.project_dataframe", return_value={"projected": 1, "failed": 0}),
        patch.object(core, "filtrar_filas_informe_final_db", side_effect=RuntimeError("sin base")),
        patch.object(core, "filtrar_filas_informe_final", side_effect=lambda df, _r: (df.copy(), {})),
        patch("contabilidad_validation.reset_contabilidad_after_informe") as reset,
        patch("period_snapshots.refresh_informe_from_excel", return_value=None),
    ):
        out = Stage6Service().run(Stage6Context(year="2026", month="Julio", publicar=publicar), ui)
    assert exit_code(out) == EXIT_OK and out["incluidas"] == 1
    resumen = pd.read_excel(path, sheet_name=core.HOJA_RESUMEN, engine="openpyxl")
    assert list(resumen.columns) == core.COLUMNAS_RESUMEN
    assert resumen.loc[0, "INS"] == "IPS"
    publicado = any(name == "report.ready" for name, _ in ui.events)
    assert publicado is publicar
    assert reset.called is publicar
