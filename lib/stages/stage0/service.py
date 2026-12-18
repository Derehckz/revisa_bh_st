"""Etapa 0 — generar Solicitud.xlsx (maestro del mes + BD-DOCENTES).

La corrida en la base la registra quien lanza la etapa (runner web u operaciones), no la etapa.
"""
from __future__ import annotations

import os

import config
import utils
from interaction.port import InteractionPort
from stages.common import cancelado, confirmar_contexto, error, resultado
from stages.context import Stage0Context
from stages.exit_codes import EXIT_ERROR, EXIT_OK
from stages.stage0 import core

STAGE = 0


def resolver_ruta_maestro(ctx: Stage0Context, ui: InteractionPort) -> str:
    """Ruta del maestro; completa ``ctx.year``/``ctx.month`` si hubo que elegir el período."""
    if ctx.ruta_maestro:
        if not ctx.month or not ctx.year:
            raise ValueError(
                "Con --ruta-maestro también debe indicar --mes y --año (se usan para la glosa y el período)."
            )
        return ctx.ruta_maestro

    if ctx.month and ctx.year:
        ruta_mes = os.path.join(config.RAIZ, str(ctx.year), ctx.month)
        if not os.path.isdir(ruta_mes):
            ui.log(f"La carpeta {ruta_mes} no existe. Se solicitará año/mes interactivo.", level="warning")
            ctx.month = None
            ctx.year = None
        else:
            ui.log(f"Procesando carpeta: {ruta_mes}", level="info")
    if not ctx.month or not ctx.year:
        año, mes = utils.resolve_año_mes(config.RAIZ, None, None)
        ctx.year, ctx.month = str(int(año)), mes
        ruta_mes = os.path.join(config.RAIZ, año, mes)

    if ctx.archivo_maestro:
        ruta_maestro = os.path.join(ruta_mes, ctx.archivo_maestro)
        if os.path.exists(ruta_maestro):
            ui.log(f"Archivo maestro directo: {ruta_maestro}", level="info")
            return ruta_maestro
        ui.log(
            f"No se encontró {ruta_maestro}. Se seleccionará interactivo entre los archivos existentes.",
            level="warning",
        )
    archivo = core.seleccionar_archivo_excel_en_carpeta(
        ruta_mes,
        "Seleccione el archivo maestro dentro de la carpeta del mes:",
        ui,
        interactivo=ctx.interactivo,
    )
    ruta_maestro = os.path.join(ruta_mes, archivo)
    ui.log(f"Archivo maestro seleccionado: {ruta_maestro}", level="success")
    return ruta_maestro


def resolver_ruta_bd(ctx: Stage0Context, ui: InteractionPort) -> str:
    if ctx.ruta_bd:
        return ctx.ruta_bd
    candidatos = [f for f in core.listar_archivos_xlsx(config.RAIZ) if "bd" in f.lower() or "docentes" in f.lower()]
    if not candidatos:
        raise FileNotFoundError(f"No se encontró un archivo BD-DOCENTES.xlsx en {config.RAIZ}")
    if len(candidatos) == 1:
        ruta_bd = os.path.join(config.RAIZ, candidatos[0])
        ui.log(f"BD seleccionada: {ruta_bd}", level="info")
        return ruta_bd
    archivo = ui.choose_option("BD-DOCENTES", "Seleccione el archivo BD-DOCENTES:", sorted(candidatos), icon="📄")
    ruta_bd = os.path.join(config.RAIZ, str(archivo))
    ui.log(f"BD-DOCENTES seleccionado: {ruta_bd}", level="success")
    return ruta_bd


class Stage0Service:
    def run(self, ctx: Stage0Context, ui: InteractionPort) -> dict:
        try:
            ctx.resolver_archivos_api()
            ruta_maestro = resolver_ruta_maestro(ctx, ui)
            ruta_bd = resolver_ruta_bd(ctx, ui)
        except (ValueError, OSError) as e:
            return error(STAGE, ui, str(e))
        for ruta in (ruta_maestro, ruta_bd):
            if not os.path.exists(ruta):
                return error(STAGE, ui, f"No se encontró: {ruta}")

        ruta_salida = ctx.ruta_salida or os.path.join(os.path.dirname(ruta_maestro), "Solicitud.xlsx")
        if not confirmar_contexto(
            ui,
            "🗂️ Contexto de ejecución",
            [("Raíz", config.RAIZ), ("Maestro", ruta_maestro), ("BD docentes", ruta_bd), ("Salida Solicitud", ruta_salida)],
            vista_previa=["Se realizará merge maestro + BD y se sobrescribirá Solicitud.xlsx."],
            mensaje="¿Continuar con la generación de Solicitud? (s/n)",
        ):
            return cancelado(STAGE, ui)

        _df, stats = core.generar_solicitud(
            ruta_maestro,
            ruta_bd,
            ui,
            ruta_salida=ctx.ruta_salida,
            mes=ctx.month,
            año=int(ctx.year),
            csv_nuevos_docentes=ctx.csv_nuevos_docentes,
            interactivo=ctx.interactivo,
        )
        resumen = {k: v for k, v in stats.items() if k != "errores"}
        if stats["errores"]:
            ui.log("Errores durante el proceso:", level="warning")
            for e in stats["errores"]:
                ui.log(f"Detalle de errores: {e}", level="info")
            out = resultado(STAGE, EXIT_ERROR, error=" | ".join(stats["errores"][:3]), stats=resumen)
        else:
            ui.log("Proceso completado sin errores.", level="success")
            out = resultado(STAGE, EXIT_OK, stats=resumen, solicitud_path=ruta_salida)
        ui.emit("session.summary", out)
        return out
