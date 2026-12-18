"""Etapa 6 — informe final: regenera la hoja «Resumen Boletas» de Solicitud.xlsx."""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone

import pandas as pd

import config
import schema_validator
import utils
from db.period_projector import project_dataframe
from domain.periods import mes_numero
from interaction.port import InteractionPort
from stages.common import cancelado, confirmar_contexto, elegir_hoja, error, resultado
from stages.context import Stage6Context
from stages.exit_codes import EXIT_OK
from stages.stage6 import core

STAGE = 6


def _write_informe_log(year: str, month: str, report_path: str) -> str | None:
    """Deja rastro en disco para el historial / badge OK del overview."""
    try:
        log_dir = os.path.join(config.RAIZ, year, month, "logs_informe")
        os.makedirs(log_dir, exist_ok=True)
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        path = os.path.join(log_dir, f"informe_{ts}.jsonl")
        row = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "stage": 6,
            "status": "success",
            "message": "Informe final generado correctamente (hoja Resumen Boletas).",
            "report_path": report_path,
            "return_code": 0,
        }
        with open(path, "w", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
        return path
    except OSError:
        return None


def _publicar(ui: InteractionPort, año: str, mes: str, ruta_excel: str) -> dict:
    """Aviso report.ready, rastro en logs_informe, reinicio de la validación de Contabilidad y snapshot."""
    report_path = os.path.abspath(ruta_excel)
    log_path = _write_informe_log(año, mes, report_path)
    ui.emit(
        "report.ready",
        {
            "path": report_path,
            "filename": "Solicitud.xlsx",
            "sheet": core.HOJA_RESUMEN,
            "label": "Informe final (hoja Resumen Boletas en Solicitud.xlsx)",
            "year": año,
            "month": mes,
            "stage_num": STAGE,
            "log_path": log_path,
        },
    )
    ui.log(
        f"Informe listo: {report_path} (hoja «Resumen Boletas»). "
        "Envíalo a Contabilidad y marca OK en el checklist antes de cerrar.",
        level="success",
    )
    extra: dict = {"report_path": report_path, "report_sheet": core.HOJA_RESUMEN, "log_path": log_path}
    try:
        import contabilidad_validation

        contabilidad_validation.reset_contabilidad_after_informe(int(año), mes)
    except Exception:
        pass
    try:
        import period_snapshots

        snap = period_snapshots.refresh_informe_from_excel(año, mes)
        if snap:
            extra["informe_snapshot"] = snap
    except Exception:
        pass
    return extra


class Stage6Service:
    def run(self, ctx: Stage6Context, ui: InteractionPort) -> dict:
        ui.header("📂 Selección de Excel y creación hoja resumen", "Generando hoja resumen de boletas")
        ui.log("[1/4] Selección de período", level="info")
        raiz = config.RAIZ
        try:
            año, mes = utils.resolve_año_mes(raiz, ctx.year, ctx.month)
        except ValueError as e:
            return error(STAGE, ui, str(e))
        ruta_mes = os.path.join(raiz, año, mes)
        ruta_excel = os.path.join(ruta_mes, "Solicitud.xlsx")
        if not os.path.isfile(ruta_excel):
            return error(STAGE, ui, f"No se encontró archivo Excel en {ruta_excel}")

        if not confirmar_contexto(
            ui,
            "🗂️ Contexto de ejecución",
            [("Raíz", raiz), ("Período", f"{mes} {año}"), ("Carpeta mes", ruta_mes), ("Excel", ruta_excel)],
            vista_previa=["Se leerán hojas y se regenerará 'Resumen Boletas'."],
            mensaje="¿Continuar con la generación del informe final? (s/n)",
        ):
            return cancelado(STAGE, ui)

        ui.log("[2/4] Lectura y filtrado de datos", level="info")
        hojas = pd.read_excel(ruta_excel, sheet_name=None, engine="openpyxl")
        hoja = elegir_hoja(ui, list(hojas), sheet=ctx.sheet, mensaje="Seleccione la hoja del Excel a procesar:")
        df_hoja = hojas[hoja]
        mes_num = mes_numero(mes)
        if mes_num > 0:
            proj = project_dataframe(year=int(año), month_num=mes_num, month_name=mes, df=df_hoja)
            ui.log(
                f"DB projector etapa 6: {proj.get('projected', 0)} sincronizadas, {proj.get('failed', 0)} fallidas.",
                level="info",
            )

        errores, avisos = schema_validator.validate_for_stage(df_hoja, "stage6_informe_final")
        for w in avisos:
            ui.log(f"[schema] {w}", level="warning")
        for e in errores:
            ui.log(f"[schema] {e}", level="error")

        df_filtrado, exclusiones = core.filtrar_para_informe(
            df_hoja, anio=int(año), mes=mes, ruta_mes=ruta_mes, ui=ui
        )
        n_excl = sum(exclusiones.values())
        if n_excl:
            detalle = ", ".join(f"{k}={v}" for k, v in sorted(exclusiones.items()))
            ui.log(f"Se excluyeron {n_excl} fila(s) del informe final ({detalle}).", level="warning")
        ui.log(f"Incluidas en Resumen Boletas: {len(df_filtrado)} de {len(df_hoja)} fila(s).", level="info")

        ui.log("[3/4] Guardando hoja resumen", level="info")
        try:
            core.guardar_resumen(ruta_excel, core.construir_resumen(df_filtrado))
        except OSError as e:
            return error(STAGE, ui, f"Error guardando Excel: {e}")
        ui.log(f"Hoja 'Resumen Boletas' sobrescrita correctamente en {ruta_excel}", level="success")
        ui.log("[4/4] Proceso completado", level="info")
        ui.log("Informe final de boletas generado correctamente.", level="success")

        extra = _publicar(ui, año, mes, ruta_excel) if ctx.publicar else {}
        out = resultado(STAGE, EXIT_OK, incluidas=len(df_filtrado), **extra)
        ui.emit("session.summary", out)
        return out
