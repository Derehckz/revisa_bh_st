"""Etapa 8 — separa BH por IP / CFT según Solicitud.xlsx."""
from __future__ import annotations

import os
from datetime import datetime

import pandas as pd

import config
import utils
from interaction.port import InteractionPort
from stages.common import cancelado, confirmar_contexto, elegir_hoja, error, resultado
from stages.context import Stage8Context
from stages.exit_codes import EXIT_OK
from stages.session_log import log_de_etapa
from stages.stage8 import core

STAGE = 8


def _cargar_mapa(ruta: str | None) -> dict | str | None:
    """Mapa RUT -> IP/CFT, el mensaje de error, o None si no se pidió."""
    if not ruta:
        return None
    try:
        from map_ip_cft import load_map_ip_cft

        mapping = load_map_ip_cft(ruta)
    except (OSError, ValueError, ImportError) as e:
        return f"No se pudo leer mapping CSV: {e}"
    if not mapping:
        return (
            "El CSV de mapeo no tiene filas IP/CFT válidas "
            "(¿elegiste Contabilidad_pagos en vez de map_ip_cft.csv?)."
        )
    return mapping


def _columna_elegida(ui: InteractionPort, df: pd.DataFrame, titulo: str, mensaje: str, *, obligatoria: bool) -> str | None:
    ui.log(titulo, level="info")
    for c in df.columns:
        ui.log(f" - {c}", level="info")
    valor = ui.prompt_text("Columna", mensaje, optional=not obligatoria)
    return valor or None


class Stage8Service:
    def run(self, ctx: Stage8Context, ui: InteractionPort) -> dict:
        ui.header("📁 Separador de BH por IP / CFT", "Clasificación automática de boletas")
        mapping = _cargar_mapa(ctx.map_csv)
        if isinstance(mapping, str):
            return error(STAGE, ui, mapping)

        raiz = config.RAIZ
        try:
            año, mes = utils.resolve_año_mes(raiz, ctx.year, ctx.month)
        except ValueError as e:
            return error(STAGE, ui, str(e))
        ruta_mes = os.path.join(raiz, año, mes)
        ruta_excel = os.path.join(ruta_mes, "Solicitud.xlsx")
        if not os.path.isfile(ruta_excel):
            return error(STAGE, ui, f"No se encontró archivo Solicitud.xlsx en {ruta_mes}")

        if ctx.no_interactive:
            ruta_fuente = ruta_mes
            ui.log(f"Modo no interactivo: carpeta fuente = {ruta_fuente}", level="info")
        else:
            ui.log(
                "Seleccione la carpeta donde están los archivos a separar "
                "(puede ser la misma carpeta del mes o una carpeta externa).",
                level="info",
            )
            ui.log(f"Opciones: 1. Usar la carpeta del mes: {ruta_mes}", level="info")
            ui.log("Opciones: 2. Ingresar ruta personalizada", level="info")
            opcion = ui.prompt_text("Carpeta fuente", "Opción (1/2)", default="1")
            ruta_fuente = ruta_mes
            if opcion == "2":
                ruta_fuente = ui.prompt_text("Carpeta fuente", "Ingresa la ruta completa de la carpeta fuente")
                if not os.path.isdir(ruta_fuente):
                    return error(STAGE, ui, f"La ruta no existe: {ruta_fuente}")

        if not confirmar_contexto(
            ui,
            "🗂️ Contexto de ejecución",
            [
                ("Raíz", raiz),
                ("Período", f"{mes} {año}"),
                ("Carpeta mes", ruta_mes),
                ("Carpeta fuente", ruta_fuente),
                ("Excel", ruta_excel),
            ],
            vista_previa=["Se separarán archivos por IP/CFT según la hoja seleccionada."],
            mensaje="¿Continuar con la separación de archivos? (s/n)",
        ):
            return cancelado(STAGE, ui)

        mover = ctx.mover or ui.confirm_option("Mover", "¿Deseas mover los archivos en lugar de copiarlos?")
        dry_run = ctx.dry_run or ui.confirm_option("Dry-run", "¿Dry-run? (solo mostrar acciones)")

        try:
            with pd.ExcelFile(ruta_excel, engine="openpyxl") as xls:
                hojas = xls.sheet_names
        except (OSError, ValueError, KeyError) as e:
            return error(STAGE, ui, f"Error leyendo el archivo Excel: {e}")
        hoja = elegir_hoja(ui, hojas, sheet=ctx.sheet, mensaje="Seleccione la hoja del Excel para usar:")
        try:
            df = pd.read_excel(ruta_excel, sheet_name=hoja, engine="openpyxl")
        except (OSError, ValueError, KeyError) as e:
            return error(STAGE, ui, f"Error leyendo la hoja '{hoja}': {e}")

        col_cat = core.encontrar_columna_categoria(df)
        if col_cat is None:
            ui.log("No se detectó automáticamente una columna con valores 'IP'/'CFT'.", level="warning")
            col_cat = _columna_elegida(
                ui,
                df,
                "Columnas disponibles:",
                "Ingresa el nombre de la columna que contiene IP/CFT (o deja vacío para no usar)",
                obligatoria=False,
            )
            if col_cat is not None and col_cat not in df.columns:
                return error(STAGE, ui, f"Columna '{col_cat}' no encontrada en el Excel.")

        carpeta_logs = os.path.join(ruta_mes, "logs_separa")
        log_file = os.path.join(carpeta_logs, f"separa_{datetime.now().strftime('%Y%m%d_%H%M%S')}.log")
        with log_de_etapa(log_file, consola=not ctx.supervised):
            ui.log("Modo de procesamiento:", level="info")
            ui.log("Modos: 1. Por filas del Excel (buscar por RUT_SIN_DV en cada fila)", level="info")
            ui.log("Modos: 2. Por archivos detectados en la carpeta (modo previo)", level="info")
            modo = ui.prompt_text("Modo", "Elige modo (1/2, default 1)", optional=True)
            if modo in ("", "1"):
                col_rut_sin = core.primera_columna(df, core.COLUMNAS_RUT_SIN_DV)
                if col_rut_sin is None:
                    col_rut_sin = _columna_elegida(
                        ui,
                        df,
                        "Columnas disponibles para seleccionar RUT_SIN_DV:",
                        "Ingresa el nombre de la columna que contiene RUT_SIN_DV (ej: 'RUT_SIN_DV' o 'RUT')",
                        obligatoria=True,
                    )
                    if col_rut_sin is None:
                        return error(STAGE, ui, "No se indicó columna de RUT_SIN_DV. Abortando.")
                col_rut_razon = core.primera_columna(df, core.COLUMNAS_RUT_RAZON)
                if col_rut_razon is None:
                    col_rut_razon = _columna_elegida(
                        ui,
                        df,
                        "Columnas disponibles (elige la que contiene Nombre/Razón o RUT RAZON):",
                        "Ingresa el nombre de la columna que contiene 'RUT RAZON' o 'NOMBRE RAZON' "
                        "(o deja vacío para no usar)",
                        obligatoria=False,
                    )
                if ctx.no_interactive and not mapping:
                    return error(STAGE, ui, "Modo no-interactive activado pero no se entregó --map. Abortando.")
                procesados, movimientos = core.procesar_por_filas(
                    df,
                    ruta_fuente,
                    ruta_mes,
                    col_rut_razon,
                    col_rut_sin,
                    ui,
                    mover=mover,
                    dry_run=dry_run,
                    mapping=mapping,
                    no_interactive=ctx.no_interactive,
                )
                if procesados > 0:
                    resumen_csv = core.guardar_resumen(carpeta_logs, movimientos)
                    if resumen_csv:
                        ui.log(f"Resumen guardado en: {resumen_csv}", level="success")
            else:
                procesados = core.procesar_carpeta_fuente(
                    ruta_fuente, ruta_mes, df, col_cat, ui, mover=mover, dry_run=dry_run
                )
            ui.log(f"Registro guardado en: {log_file}", level="info")

        out = resultado(STAGE, EXIT_OK, archivos=procesados, log_path=log_file)
        ui.emit("session.summary", out)
        return out
