"""Etapa 9 — carpetas por docente bajo IP/CFT (lógica sin I/O de consola)."""
from __future__ import annotations

import csv
import logging
import os
import re
import shutil
from datetime import datetime

import pandas as pd

import config
import utils
from domain import institutions
from interaction.port import InteractionPort

obtener_institucion = institutions.tipo_por_location

_COLUMNAS_RUT = ["RUT", "RUT_SIN_DV", "Rut", "rut"]
_COLUMNAS_NOMBRE = ["Nombre Docente", "NAME", "Name", "NOMBRE", "Nombre"]
_COLUMNAS_LOCATION = ["LOCATION", "Location", "location"]


def normalizar_nombre_carpeta(nombre) -> str:
    """Normaliza el nombre para usarlo como nombre de carpeta."""
    if not nombre:
        return "SinNombre"
    nombre = str(nombre).strip()
    nombre = re.sub(r'[<>:"/\\|?*]', "", nombre)
    nombre = re.sub(r"\s+", " ", nombre)
    return nombre[:100]


def archivo_boleta_para_docente(nombre: str, candidatos: list[str]) -> bool:
    low = nombre.lower()
    prefijo = config.PREFIJO.lower()
    if not low.startswith(prefijo) or not (low.endswith(".pdf") or low.endswith(".xml")):
        return False
    resto = low[len(prefijo) :]
    for c in candidatos:
        c = str(c).lower()
        if not c:
            continue
        if resto.startswith(c) or resto.startswith(c.lstrip("0") or "0"):
            return True
    return False


def preparar_filas(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame] | str:
    """(filas sin duplicados con EMPLID/NAME/RUT_SIN_DV/LOCATION, duplicados) o el mensaje de error."""
    col_rut = next((c for c in _COLUMNAS_RUT if c in df.columns), None)
    col_nombre = next((c for c in _COLUMNAS_NOMBRE if c in df.columns), None)
    col_loc = next((c for c in _COLUMNAS_LOCATION if c in df.columns), None)
    if col_rut is None or col_nombre is None or col_loc is None:
        return (
            "No se encontraron columnas necesarias. Buscando columnas: RUT, Nombre Docente, LOCATION. "
            f"Columnas encontradas: {list(df.columns)}"
        )
    df = df.copy()
    df["RUT_CAN"] = df[col_rut].astype(str).str.replace(r"[^0-9]", "", regex=True).str.strip()
    df["NAME_CAN"] = df[col_nombre].astype(str).str.strip()
    df["LOCATION_CAN"] = df[col_loc].astype(str).str.strip()
    df["_dup_key"] = (
        df["RUT_CAN"].fillna("") + "||" + df["NAME_CAN"].fillna("") + "||" + df["LOCATION_CAN"].fillna("")
    )
    duplicados = df.duplicated(subset=["_dup_key"], keep="first")
    limpio = df[~duplicados].copy()
    for destino, origen in (("EMPLID", "RUT_CAN"), ("NAME", "NAME_CAN"), ("RUT_SIN_DV", "RUT_CAN"), ("LOCATION", "LOCATION_CAN")):
        if destino not in limpio.columns:
            limpio[destino] = limpio[origen]
    return limpio, df[duplicados]


def procesar_docentes(
    df: pd.DataFrame,
    ruta_mes: str,
    ui: InteractionPort,
    *,
    copiar_boletas_raiz: bool = False,
) -> tuple[int, list[tuple]]:
    """Crea la carpeta de cada docente; devuelve (procesados, filas del resumen)."""
    procesados = 0
    resumen: list[tuple] = []
    total = len(df)
    for n, (idx, fila) in enumerate(df.iterrows(), start=1):
        try:
            emplid = str(fila.get("EMPLID", "")).strip()
            nombre = str(fila.get("NAME", "")).strip()
            rut_sin_dv = str(fila.get("RUT_SIN_DV", "")).strip()
            location = str(fila.get("LOCATION", "")).strip()
            if not emplid or not nombre or not rut_sin_dv:
                logging.warning(f"Fila {idx+1}: campos vacíos (EMPLID={emplid}, NAME={nombre}, RUT={rut_sin_dv})")
                continue
            institucion = obtener_institucion(location)
            if not institucion:
                logging.warning(f"Fila {idx+1}: LOCATION inválida ({location})")
                continue
            emplid_name = f"{emplid}_{normalizar_nombre_carpeta(nombre)}"
            carpeta = os.path.join(ruta_mes, institucion, emplid_name)
            os.makedirs(carpeta, exist_ok=True)
            if copiar_boletas_raiz:
                _copiar_boletas(ruta_mes, carpeta, emplid, rut_sin_dv)
            ui.log(f"Docente: {emplid_name} ({institucion})", level="info")
            logging.info(f"Carpeta creada/verificada: {carpeta}")
            resumen.append((idx + 1, emplid, nombre, rut_sin_dv, institucion, emplid_name))
            procesados += 1
        except Exception as e:
            logging.error(f"Error procesando fila {idx+1}: {e}")
            ui.log(f"Fila {idx+1}: {e}", level="error")
        finally:
            ui.progress(n, total, label="Procesando docentes")
    ui.log(f"Proceso finalizado\nDocentes procesados: {procesados}", level="success")
    return procesados, resumen


def _copiar_boletas(ruta_mes: str, carpeta: str, emplid: str, rut_sin_dv: str) -> None:
    candidatos = [
        c
        for c in dict.fromkeys([utils.normalizar_rut_digits(emplid), utils.normalizar_rut_digits(rut_sin_dv)])
        if c
    ]
    for ext in (".pdf", ".xml"):
        for fn in os.listdir(ruta_mes):
            if not fn.lower().endswith(ext):
                continue
            ruta_fn = os.path.join(ruta_mes, fn)
            if not os.path.isfile(ruta_fn) or not archivo_boleta_para_docente(fn, candidatos):
                continue
            dest = os.path.join(carpeta, fn)
            if not os.path.exists(dest):
                shutil.copy2(ruta_fn, dest)
                logging.info("Copiado a carpeta docente: %s -> %s", fn, dest)


def guardar_csv_duplicados(carpeta_logs: str, duplicados: pd.DataFrame) -> str | None:
    if duplicados.empty:
        return None
    ruta = os.path.join(carpeta_logs, f'duplicados_agrupa_{datetime.now().strftime("%Y%m%d_%H%M%S")}.csv')
    try:
        duplicados.to_csv(ruta, index=False, encoding="utf-8")
    except OSError as e:
        logging.error(f"Error guardando CSV de duplicados: {e}")
        return None
    logging.info(f"Duplicados guardados en: {ruta}")
    return ruta


def guardar_resumen(carpeta_logs: str, resumen: list[tuple]) -> str | None:
    if not resumen:
        return None
    ruta = os.path.join(carpeta_logs, f'resumen_agrupa_{datetime.now().strftime("%Y%m%d_%H%M%S")}.csv')
    try:
        with open(ruta, "w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            w.writerow(["Fila", "EMPLID", "Nombre", "RUT_SIN_DV", "Institucion", "Carpeta_Creada"])
            for info in resumen:
                w.writerow(info)
    except OSError as e:
        logging.error(f"Error guardando resumen CSV: {e}")
        return None
    logging.info(f"Resumen guardado en: {ruta}")
    return ruta
