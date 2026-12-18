"""Etapa 9 — agrupa por docente: una carpeta por docente bajo IP/CFT."""
from __future__ import annotations

import logging
import os
from datetime import datetime

import pandas as pd

import config
import utils
from interaction.port import InteractionPort
from stages.common import cancelado, confirmar_contexto, elegir_hoja, error, resultado
from stages.context import Stage9Context
from stages.exit_codes import EXIT_OK
from stages.session_log import log_de_etapa
from stages.stage9 import core

STAGE = 9


class Stage9Service:
    def run(self, ctx: Stage9Context, ui: InteractionPort) -> dict:
        ui.header("📁 Agrupa docentes por Institución (IP/CFT)", "Creación de estructura de carpetas")
        raiz = config.RAIZ
        try:
            año, mes = utils.resolve_año_mes(raiz, ctx.year, ctx.month)
        except ValueError as e:
            return error(STAGE, ui, str(e))
        ruta_mes = os.path.join(raiz, año, mes)
        ruta_excel = os.path.join(ruta_mes, "Solicitud.xlsx")
        if not os.path.isfile(ruta_excel):
            return error(STAGE, ui, f"No se encontró archivo Solicitud.xlsx en {ruta_mes}")

        if not confirmar_contexto(
            ui,
            "🗂️ Contexto de ejecución",
            [("Raíz", raiz), ("Período", f"{mes} {año}"), ("Carpeta mes", ruta_mes), ("Excel", ruta_excel)],
            vista_previa=["Se crearán carpetas por docente bajo IP/CFT."],
            mensaje="¿Continuar con la agrupación por docente? (s/n)",
        ):
            return cancelado(STAGE, ui)

        try:
            with pd.ExcelFile(ruta_excel, engine="openpyxl") as xls:
                hojas = xls.sheet_names
        except (OSError, ValueError, KeyError) as e:
            return error(STAGE, ui, f"Error leyendo Excel: {e}")
        hoja = elegir_hoja(
            ui, hojas, sheet=ctx.sheet, canonical="Resumen Boletas", mensaje="Seleccione la hoja del Excel:"
        )
        try:
            df = pd.read_excel(ruta_excel, sheet_name=hoja, engine="openpyxl")
        except (OSError, ValueError, KeyError) as e:
            return error(STAGE, ui, f"Error leyendo hoja '{hoja}': {e}")

        preparado = core.preparar_filas(df)
        if isinstance(preparado, str):
            return error(STAGE, ui, preparado)
        filas, duplicados = preparado

        carpeta_logs = os.path.join(ruta_mes, "logs_agrupa")
        log_file = os.path.join(carpeta_logs, f"agrupa_{datetime.now().strftime('%Y%m%d_%H%M%S')}.log")
        with log_de_etapa(log_file, consola=not ctx.supervised):
            logging.info(f"Iniciando agrupación de docentes para {año}/{mes}, hoja: {hoja}")
            dup_csv = core.guardar_csv_duplicados(carpeta_logs, duplicados)
            if dup_csv:
                ui.log(f"Se detectaron duplicados. Archivo con duplicados: {dup_csv}", level="warning")
            procesados, resumen = core.procesar_docentes(
                filas, ruta_mes, ui, copiar_boletas_raiz=ctx.agrupar_archivos
            )
            resumen_csv = core.guardar_resumen(carpeta_logs, resumen)
            if resumen_csv:
                ui.log(f"Resumen guardado en: {resumen_csv}", level="success")
            ui.log(f"Log guardado en: {log_file}", level="info")
            logging.info("Proceso completado.")

        out = resultado(STAGE, EXIT_OK, docentes=procesados, log_path=log_file)
        ui.emit("session.summary", out)
        return out
