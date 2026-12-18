"""Etapa 8 — separa los PDF/XML de boletas en carpetas IP / CFT (lógica sin consola)."""
from __future__ import annotations

import csv
import logging
import os
import re
import shutil
from datetime import datetime

import pandas as pd

import utils
from interaction.port import InteractionPort

COLUMNAS_RUT_SIN_DV = ["RUT_SIN_DV", "RUT SIN DV", "RUT_SIN_D V", "RUT_SIN_D", "RUT"]
COLUMNAS_RUT_RAZON = ["RUT RAZON", "RUT_RAZON", "NOMBRE RAZON", "NOMBRE_RAZON"]
_EXTENSIONES = (".pdf", ".xml")


def encontrar_columna_categoria(df):
    """Columna que contiene IP/CFT: primero las de razón social; luego cualquiera con valores 'IP'/'CFT'."""
    for p in ["NOMBRE RAZON", "NOMBRE_RAZON", "RUT RAZON", "RUT_RAZON"]:
        if p in df.columns:
            return p
    for col in df.columns:
        try:
            vals = df[col].astype(str).str.strip().str.upper()
            if vals.isin(["IP", "CFT"]).any():
                return col
        except Exception:
            continue
    return None


def clasificar_por_nombre(nombre):
    """Clasifica una cadena de nombre de razón social en 'IP' o 'CFT' o None."""
    if not isinstance(nombre, str):
        return None
    s = nombre.strip().upper()
    if (
        "INSTITUTO PROFESIONAL" in s
        or "\tINSTITUTO" in s
        or " INSTITUTO" in s
        or " IP " in s
        or s.endswith(" IP")
        or s.startswith("IP ")
    ):
        return "IP"
    if "FORMACIÓN TÉCNICA" in s or "FORMACION TECNICA" in s or "CENTRO DE FORMACIÓN TÉCNICA" in s or "CFT" in s:
        return "CFT"
    if "INSTITUTO" in s and "PROFESIONAL" in s:
        return "IP"
    if "FORMACION" in s and "TECNICA" in s:
        return "CFT"
    return None


def categoria_literal(texto):
    """'IP' o 'CFT' solo si aparece como palabra completa (no dentro de 'IPS' o 'RECIPIENTE')."""
    upper = str(texto or "").upper()
    if re.search(r"\bIP\b", upper):
        return "IP"
    if re.search(r"\bCFT\b", upper):
        return "CFT"
    return None


def rut_de_archivo(nombre):
    """Dígitos del RUT emisor en un nombre bhe_<rut>[-dv]_..., o '' si no sigue ese formato."""
    m = re.match(r"(?i)bhe_([\d.]+)", nombre)
    return re.sub(r"\D", "", m.group(1)) if m else ""


def hallar_fila_por_nombre(df, nombre_archivo):
    """Índice de la fila que referencia el archivo (columnas de archivo, cualquier columna, o el nombre sin extensión)."""
    nombre_norm = nombre_archivo.strip()
    for c in ["archivo_xml", "Archivo_XML_Usado", "Archivo PDF", "archivo_pdf", "Archivo"]:
        if c in df.columns:
            try:
                match = df.index[df[c].astype(str).str.strip().eq(nombre_norm)]
                if len(match) > 0:
                    return match[0]
            except Exception:
                pass
    for col in df.columns:
        try:
            match = df.index[df[col].astype(str).str.strip().eq(nombre_norm)]
            if len(match) > 0:
                return match[0]
        except Exception:
            continue
    base = os.path.splitext(nombre_norm)[0]
    for col in df.columns:
        try:
            vals = df[col].astype(str).str.strip().str.replace(r"\..*$", "", regex=True)
            match = df.index[vals.eq(base)]
            if len(match) > 0:
                return match[0]
        except Exception:
            continue
    return None


def _copiar_o_mover(src: str, dst: str, *, mover: bool, dry_run: bool, renombrar: bool, ui: InteractionPort | None):
    if dry_run:
        msg = f"[DRY-RUN] {('Mover' if mover else 'Copiar')} {src} -> {dst}"
        logging.info(msg)
        if ui is not None:
            ui.log(msg, level="info")
        return
    try:
        if mover:
            shutil.move(src, dst)
            logging.info(f"Movido: {src} -> {dst}")
            if ui is not None:
                ui.log(f"MOVIDO: {src} -> {dst}", level="success")
            return
        if renombrar and os.path.exists(dst):
            base, ext = os.path.splitext(dst)
            i = 1
            nuevo = f"{base}_{i}{ext}"
            while os.path.exists(nuevo):
                i += 1
                nuevo = f"{base}_{i}{ext}"
            dst = nuevo
        shutil.copy2(src, dst)
        logging.info(f"Copiado: {src} -> {dst}")
        if ui is not None:
            ui.log(f"COPIADO: {src} -> {dst}", level="success")
    except Exception as e:
        logging.error(f"Error al copiar/mover {src} -> {dst}: {e}")
        if ui is not None:
            ui.log(f"Error al copiar/mover {src} -> {dst}: {e}", level="error")


def procesar_carpeta_fuente(
    ruta_fuente, ruta_destino_mes, df, columna_categoria, ui: InteractionPort, *, mover=False, dry_run=False
):
    """Clasifica cada bhe_*.pdf/xml de la carpeta fuente según la fila que lo nombra; sin fila va a 'SinClasificar'."""
    os.makedirs(ruta_destino_mes, exist_ok=True)
    rutas = [f for f in os.listdir(ruta_fuente) if f.lower().startswith("bhe_") and f.lower().endswith(_EXTENSIONES)]
    if not rutas:
        ui.log("No se encontraron archivos 'bhe_' PDF/XML en la carpeta seleccionada.", level="warning")
        return 0

    procesados = 0
    for n, nombre in enumerate(rutas, start=1):
        idx = hallar_fila_por_nombre(df, nombre)
        categoria = None
        if idx is not None and columna_categoria is not None:
            try:
                categoria = str(df.at[idx, columna_categoria]).strip()
            except Exception:
                categoria = None
        if categoria:
            carpeta_cat = None
            try:
                col_upper = (columna_categoria or "").upper()
                if "RUT" in col_upper and "NOMBRE RAZON" in df.columns:
                    carpeta_cat = clasificar_por_nombre(str(df.at[idx, "NOMBRE RAZON"]))
                else:
                    carpeta_cat = clasificar_por_nombre(str(categoria))
            except Exception:
                carpeta_cat = None
            if carpeta_cat is None:
                carpeta_cat = categoria_literal(categoria) or "Otros"
        else:
            carpeta_cat = "SinClasificar"

        carpeta_dest = os.path.join(ruta_destino_mes, carpeta_cat)
        os.makedirs(carpeta_dest, exist_ok=True)
        _copiar_o_mover(
            os.path.join(ruta_fuente, nombre),
            os.path.join(carpeta_dest, nombre),
            mover=mover,
            dry_run=dry_run,
            renombrar=False,
            ui=None,
        )
        procesados += 1
        ui.progress(n, len(rutas), label="Procesando archivos")

    ui.log(f"Proceso finalizado. Archivos procesados: {procesados}", level="success")
    return procesados


def _categoria_de_fila(df, idx, fila, col_rut_razon):
    rut_razon = fila.get(col_rut_razon, "") if col_rut_razon in df.columns else ""
    categoria = clasificar_por_nombre(str(rut_razon)) if rut_razon else None
    if categoria is None and isinstance(rut_razon, str):
        categoria = categoria_literal(rut_razon)
    if categoria is None:
        nombre_rs = None
        try:
            if col_rut_razon and "RUT" in col_rut_razon.upper() and "NOMBRE RAZON" in df.columns:
                nombre_rs = str(df.at[idx, "NOMBRE RAZON"])
            elif col_rut_razon and col_rut_razon in df.columns:
                nombre_rs = str(fila.get(col_rut_razon, ""))
        except Exception:
            nombre_rs = None
        if nombre_rs:
            categoria = clasificar_por_nombre(nombre_rs)
    return categoria


def _preguntar_categoria(ui: InteractionPort, fila_num: int, clave_rut: str) -> str | None:
    """'IP'/'CFT' según el usuario; None si no responde (sin usuario no hay respuesta)."""
    while True:
        resp = ui.prompt_text(
            "Clasificación IP/CFT",
            f"No se pudo clasificar automáticamente la fila {fila_num} (RUT: {clave_rut}). Es IP o CFT? [I/C]",
        ).strip().upper()
        if not resp:
            return None
        if resp in ("I", "IP"):
            return "IP"
        if resp in ("C", "CFT"):
            return "CFT"
        ui.log("Respuesta inválida. Escribe I (IP) o C (CFT).", level="error")


def procesar_por_filas(
    df,
    ruta_fuente,
    ruta_destino_mes,
    col_rut_razon,
    col_rut_sin_dv,
    ui: InteractionPort,
    *,
    mover=False,
    dry_run=False,
    mapping=None,
    no_interactive=False,
):
    """Por cada fila: busca bhe_{rut_sin_dv}-* (.pdf/.xml) y lo deja en la carpeta IP/CFT de su razón social."""
    archivos_procesados = 0
    movimientos = []
    decision_por_rut: dict[str, str] = {}
    total = len(df)

    for n, (idx, fila) in enumerate(df.iterrows(), start=1):
        try:
            rut_sin_dv = str(fila.get(col_rut_sin_dv, "")).strip()
            if not rut_sin_dv:
                logging.info(f"Fila {idx+1}: RUT_SIN_DV vacío, se omite")
                continue
            rut_digits = utils.normalizar_rut_digits(rut_sin_dv)
            if not rut_digits:
                logging.info(f"Fila {idx+1}: RUT_SIN_DV vacío o no numérico ('{rut_sin_dv}'), se omite")
                continue

            categoria = _categoria_de_fila(df, idx, fila, col_rut_razon)
            if categoria is None:
                clave_rut = str(fila.get(col_rut_sin_dv, "")).strip() or str(fila.get(col_rut_razon, "")).strip()
                if mapping and clave_rut in mapping:
                    categoria = mapping[clave_rut]
                elif clave_rut in decision_por_rut:
                    categoria = decision_por_rut[clave_rut]
                elif no_interactive:
                    logging.warning(f"No-interactive: no hay clasificación para RUT {clave_rut}, se omite")
                    continue
                else:
                    categoria = _preguntar_categoria(ui, idx + 1, clave_rut)
                    if categoria is None:
                        logging.error(f"Error procesando fila {idx+1}: sin clasificación IP/CFT para RUT {clave_rut}")
                        continue
                    decision_por_rut[clave_rut] = categoria

            carpeta_cat = categoria if categoria else "CFT"
            patron_prefijo = f"bhe_{rut_digits}-"
            archivos_en_fuente = os.listdir(ruta_fuente)
            encontrados = [
                f
                for f in archivos_en_fuente
                if f.lower().startswith(patron_prefijo.lower()) and f.lower().endswith(_EXTENSIONES)
            ]
            if not encontrados:
                # Nombres con puntos o sin guion (bhe_12.345.678_...): el RUT del nombre debe ser idéntico.
                encontrados = [
                    f for f in archivos_en_fuente if rut_de_archivo(f) == rut_digits and f.lower().endswith(_EXTENSIONES)
                ]
            if not encontrados:
                logging.info(f"Fila {idx+1} ({rut_sin_dv}): no se encontraron archivos para patrón {patron_prefijo}")
                ui.log(f"Fila {idx+1}: no se encontraron archivos para RUT {rut_sin_dv} ({patron_prefijo})", level="warning")
                continue

            carpeta_dest = os.path.join(ruta_destino_mes, carpeta_cat)
            os.makedirs(carpeta_dest, exist_ok=True)
            ui.log(f"Fila {idx+1}: encontrados {len(encontrados)} archivo(s) para RUT {rut_sin_dv}: {encontrados}")
            for nombre in encontrados:
                _copiar_o_mover(
                    os.path.join(ruta_fuente, nombre),
                    os.path.join(carpeta_dest, nombre),
                    mover=mover,
                    dry_run=dry_run,
                    renombrar=True,
                    ui=ui,
                )
                movimientos.append((idx + 1, rut_sin_dv, nombre, carpeta_cat))
                archivos_procesados += 1
        except Exception as e:
            logging.error(f"Error procesando fila {idx+1}: {e}")
        finally:
            ui.progress(n, total, label="Procesando filas")

    ui.log(f"Proceso por filas finalizado. Archivos procesados: {archivos_procesados}", level="success")
    return archivos_procesados, movimientos


def guardar_resumen(carpeta_logs: str, movimientos: list[tuple]) -> str | None:
    ruta = os.path.join(carpeta_logs, f'resumen_separa_{datetime.now().strftime("%Y%m%d_%H%M%S")}.csv')
    try:
        with open(ruta, "w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            w.writerow(["Fila", "RUT_SIN_DV", "Archivo", "Categoria"])
            for r in movimientos:
                w.writerow(r)
    except Exception as e:
        logging.error(f"No se pudo escribir resumen CSV: {e}")
        return None
    return ruta


def primera_columna(df: pd.DataFrame, candidatas: list[str]) -> str | None:
    return next((c for c in candidatas if c in df.columns), None)
