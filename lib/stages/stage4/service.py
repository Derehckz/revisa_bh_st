"""Etapa 4 — extracción datos XML al Excel."""
from __future__ import annotations

import contextlib

import logging
import os
from datetime import datetime

import pandas as pd
from openpyxl import load_workbook

from domain.periods import mes_numero
import schema_validator
import utils
from db import file_repository
from db.period_projector import project_dataframe
from interaction.exceptions import SessionCancelled
from interaction.port import InteractionPort
from stages.session_log import log_de_etapa
from stages.context import Stage4Context
from stages.stage4 import extraction_core as core
from stages.streamlined import confirm_unless_streamlined

RAIZ = core.RAIZ


class Stage4Service:
    def run(self, ctx: Stage4Context, ui: InteractionPort) -> dict:
        with contextlib.ExitStack() as pila:
            return self._run(ctx, ui, pila)

    def _run(self, ctx: Stage4Context, ui: InteractionPort, pila: contextlib.ExitStack) -> dict:
        ui.header("Extracción de datos XML al Excel", "Rellena columnas *_XML en Solicitud")

        try:
            año, mes = utils.resolve_año_mes(RAIZ, ctx.year, ctx.month)
        except ValueError as e:
            ui.log(str(e), level="error")
            return {"ok": False}

        ruta_mes = os.path.join(RAIZ, año, mes)
        if ctx.month_dir:
            candidate = ctx.month_dir
            if not os.path.isabs(candidate):
                candidate = os.path.join(RAIZ, candidate)
            ruta_mes = os.path.abspath(candidate)
            if not os.path.isdir(ruta_mes):
                ui.log(f"Carpeta no existe: {ruta_mes}", level="error")
                return {"ok": False}
        mes_num = mes_numero(mes)
        periodo_id = None
        if mes_num > 0:
            periodo_id = file_repository.get_or_create_periodo(
                anio=int(año),
                mes_num=mes_num,
                mes_nombre=mes,
            )

        ruta_logs = os.path.join(ruta_mes, "logs_extraccion_xml_excel")
        os.makedirs(ruta_logs, exist_ok=True)
        ruta_log_file = os.path.join(
            ruta_logs, datetime.now().strftime("extraccion_%Y%m%d_%H%M%S.log")
        )
        pila.enter_context(log_de_etapa(ruta_log_file, consola=not ctx.supervised))

        excel_name = ctx.excel_file or "Solicitud.xlsx"
        ruta_excel = excel_name if os.path.isabs(excel_name) else os.path.join(ruta_mes, excel_name)
        if not os.path.isfile(ruta_excel):
            ui.log(f"No se encontró Excel: {ruta_excel}", level="error")
            return {"ok": False}

        ui.table(
            "Contexto",
            [
                ("Raíz", RAIZ),
                ("Período", f"{mes} {año}"),
                ("Carpeta mes", ruta_mes),
                ("Excel", ruta_excel),
                ("Logs", ruta_log_file),
            ],
        )

        if not confirm_unless_streamlined(
            ui,
            ctx.streamlined,
            "Continuar",
            "¿Extraer datos de los XML al Excel?",
            default=False,
        ):
            ui.log("Cancelado.", level="warning")
            return {"ok": False, "cancelled": True}

        wb = load_workbook(ruta_excel, read_only=True)
        hojas = wb.sheetnames
        wb.close()

        if ctx.sheet and ctx.sheet in hojas:
            hoja = ctx.sheet
        elif len(hojas) == 1:
            hoja = hojas[0]
        elif utils.is_non_interactive():
            hoja = utils.pick_excel_sheet(hojas)
        else:
            hoja = str(
                ui.choose_option(
                    "Hoja Excel",
                    "Seleccione la hoja donde agregar datos XML",
                    hojas,
                    icon="📄",
                )
            )

        df = pd.read_excel(ruta_excel, sheet_name=hoja, engine="openpyxl")

        con_xml = 0
        if "archivo_xml" in df.columns:
            con_xml = int(df["archivo_xml"].astype(str).str.strip().ne("").sum())
        ui.emit("scan.ready", {"rows_with_xml": con_xml, "total_rows": len(df), "sheet": hoja})

        canonical_errors, canonical_warnings = schema_validator.validate_for_stage(
            df, "stage4_extraccion_xml"
        )
        for w in canonical_warnings:
            logging.warning(f"[stage4] WARN {w}")
            ui.log(f"[schema] {w}", level="warning")
        for e in canonical_errors:
            logging.error(f"[stage4] ERROR {e}")
            ui.log(f"[schema] {e}", level="error")
        if canonical_errors and ctx.strict:
            ui.log("Validación estricta: abortando.", level="error")
            return {"ok": False}

        hay_datos_ok = (
            df["Observaciones_XML"].astype(str).str.strip().str.lower().eq("datos extraídos ok").any()
            if "Observaciones_XML" in df.columns
            else False
        )
        sobrescribir_ok = self._resolve_overwrite(ui, ctx, hay_datos_ok)

        if ctx.supervised and not confirm_unless_streamlined(
            ui,
            ctx.streamlined,
            "Procesar",
            f"¿Procesar {len(df)} filas de «{hoja}»?",
            default=True,
        ):
            return {"ok": False, "cancelled": True}

        xml_pendientes: list[dict] = []
        try:
            df, stats = core.procesar_filas(
                df,
                ruta_mes,
                periodo_id=periodo_id,
                sobrescribir_ok=sobrescribir_ok,
                ui=ui,
                xml_pendientes=xml_pendientes,
            )
        except SessionCancelled:
            return {"ok": False, "cancelled": True}

        if ctx.supervised and not confirm_unless_streamlined(
            ui,
            ctx.streamlined,
            "Guardar Excel",
            "¿Guardar Solicitud.xlsx con los datos extraídos?",
            default=True,
        ):
            result = {"ok": True, "excel_saved": False, **stats}
            ui.emit("session.summary", result)
            return result

        ui.log("Guardando Solicitud.xlsx…", level="info")
        saved = core.guardar_excel(df, ruta_excel, hoja, ui)
        if saved:
            core.aplicar_xml_pendientes(xml_pendientes)
            if mes_num > 0:
                proj = project_dataframe(
                    year=int(año),
                    month_num=mes_num,
                    month_name=mes,
                    df=df,
                )
                ui.log(
                    f"DB projector: {proj.get('projected', 0)} fila(s) sincronizadas, "
                    f"{proj.get('failed', 0)} con fallo.",
                    level="info",
                )
        result = {"ok": saved, "excel_saved": saved, "log_file": ruta_log_file, **stats}
        ui.emit("session.summary", result)
        if saved:
            ui.header("Extracción finalizada", f"Éxitos: {stats.get('exitos', 0)}")
        return result

    def _resolve_overwrite(
        self, ui: InteractionPort, ctx: Stage4Context, hay_datos_ok: bool
    ) -> bool:
        if not hay_datos_ok:
            return False
        if ctx.overwrite_ok is not None:
            return ctx.overwrite_ok
        if utils.is_non_interactive():
            ui.log("No se sobrescriben filas con «Datos extraídos OK».", level="info")
            return False
        return ui.confirm_yes_no(
            "Sobrescribir",
            "¿Sobrescribir filas que ya tienen «Datos extraídos OK»?",
            default=False,
        )
