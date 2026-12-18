"""Etapa 10 — revisa carpetas IP/CFT y genera el Excel de control."""
from __future__ import annotations

import os

import pandas as pd

import config
import utils
from interaction.port import InteractionPort
from stages.common import cancelado, confirmar_contexto, error, resultado
from stages.context import Stage10Context
from stages.exit_codes import EXIT_OK
from stages.stage10 import core

STAGE = 10
_OPCIONES_SIN_REGISTROS = [
    "Re-evaluar ahora (ignorar marcadores .revisado)",
    "Eliminar marcadores .revisado y reintentar",
    "Salir",
]


def _elegir_carpeta(ui: InteractionPort, pedida: str | None, base: str, que: str) -> str | None:
    opciones = utils.listar_carpetas(base)
    if not opciones:
        return None
    return pedida or str(ui.choose_option(que.capitalize(), f"Seleccione el {que}:", sorted(opciones), icon="🗓️"))


class Stage10Service:
    def run(self, ctx: Stage10Context, ui: InteractionPort) -> dict:
        ui.header("🔎 REVISIÓN DE CARPETAS IP/CFT")
        raiz = config.RAIZ
        año = _elegir_carpeta(ui, ctx.year, raiz, "año")
        if año is None:
            return error(STAGE, ui, "No hay carpetas de año en la ruta configurada.")
        if año not in utils.listar_carpetas(raiz):
            return error(STAGE, ui, f"El año '{año}' no existe en {raiz}")
        ruta_año = os.path.join(raiz, año)
        mes = _elegir_carpeta(ui, ctx.month, ruta_año, "mes")
        if mes is None:
            return error(STAGE, ui, f"No hay carpetas de mes en {ruta_año}")
        if mes not in utils.listar_carpetas(ruta_año):
            return error(STAGE, ui, f"El mes '{mes}' no existe en {ruta_año}")
        ruta_mes = os.path.join(ruta_año, mes)
        procesos = max(1, ctx.processes)

        if not confirmar_contexto(
            ui,
            "🗂️ Contexto de ejecución",
            [
                ("Raíz", raiz),
                ("Período", f"{mes} {año}"),
                ("Carpeta mes", ruta_mes),
                ("Dry-run", "Sí" if ctx.dry_run else "No"),
                ("Procesos", str(procesos)),
            ],
            vista_previa=["Se revisarán carpetas IP/CFT y se generará Excel de control."],
            mensaje="¿Continuar con la revisión de carpetas? (s/n)",
        ):
            return cancelado(STAGE, ui)

        institutos = [
            d for d in os.listdir(ruta_mes) if os.path.isdir(os.path.join(ruta_mes, d)) and d.upper() in ("IP", "CFT")
        ]
        if not institutos:
            return error(STAGE, ui, "No se encontraron carpetas 'IP' o 'CFT' en el mes seleccionado.")
        if ctx.institucion:
            institutos = [i for i in institutos if i.upper() == ctx.institucion.upper()]
        ui.log(f"Se analizarán las siguientes instituciones: {', '.join(institutos)}", level="info")

        opts = core.OpcionesRevision(
            dry_run=ctx.dry_run, force=ctx.force, mark=ctx.mark, ocr=ctx.ocr, rename=ctx.rename
        )

        def _trabajos(o: core.OpcionesRevision) -> list[tuple]:
            out = []
            for institucion in institutos:
                ruta_institucion = os.path.join(ruta_mes, institucion)
                for carpeta in os.listdir(ruta_institucion):
                    if os.path.isdir(os.path.join(ruta_institucion, carpeta)):
                        out.append((institucion, ruta_mes, carpeta, o))
            return out

        def _ejecutar(o: core.OpcionesRevision) -> list[dict]:
            trabajos = _trabajos(o)
            total = len(trabajos)

            def _hook(current, _total, _res):
                ui.progress(current, total, label="Revisando carpetas")
                ui.emit("folder.progress", {"current": current, "total": total})

            return core.ejecutar_trabajos(trabajos, procesos, progress_hook=_hook)

        ui.log(f"Usando {procesos} procesos para analizar {len(_trabajos(opts))} carpetas...", level="info")
        registros = _ejecutar(opts)

        if not registros:
            ui.log(
                "No se encontraron docentes para analizar. Puede deberse a carpetas ya marcadas como revisadas (.revisado).",
                level="warning",
            )
            eleccion = ui.choose_option("Sin registros", "¿Qué quieres hacer?", _OPCIONES_SIN_REGISTROS, icon="❓")
            if eleccion == _OPCIONES_SIN_REGISTROS[0]:
                ui.log("Re-evaluando ignorando marcadores (.revisado)...", level="info")
                registros = _ejecutar(core.OpcionesRevision(**{**vars(opts), "force": True}))
            elif eleccion == _OPCIONES_SIN_REGISTROS[1]:
                if ctx.dry_run:
                    ui.log(
                        "Estás en modo --dry-run: no se eliminarán los marcadores. Ejecuta sin --dry-run para borrar.",
                        level="warning",
                    )
                else:
                    n = core.eliminar_marcadores(ruta_mes, institutos)
                    ui.log(f"Se eliminaron {n} marcadores. Reintentando análisis...", level="info")
                    registros = _ejecutar(opts)
            else:
                return cancelado(STAGE, ui, "Saliendo sin procesar.")

        df = pd.DataFrame(registros)
        if df.empty:
            return error(STAGE, ui, "No se encontraron docentes para analizar.")
        est = core.calcular_estadisticas_revision(df)
        try:
            salida = core.guardar_excel_revision(ruta_mes, est["df"], est)
        except OSError as e:
            return error(STAGE, ui, f"Error guardando Excel: {e}")
        ui.log(f"Archivo de revisión guardado en: {salida}", level="success")
        ui.log(
            f"📊 {est['total_encontrado']}/{est['total_esperado']} archivos presentes ({est['pct_presente']:.2f}%). "
            f"Carpetas completas: {est['carpetas_completas']}/{est['total_carpetas']}. "
            f"Faltan: {est['total_faltante']} archivos.",
            level="info",
        )
        out = resultado(STAGE, EXIT_OK, carpetas=est["total_carpetas"], excel_path=salida)
        ui.emit("session.summary", out)
        return out
