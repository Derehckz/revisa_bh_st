"""Recepción "viva": mientras el paso 3 no dejó marca, Avance refleja las boletas ya descargadas."""
from __future__ import annotations

import os
import threading
from typing import Any

from domain.cells import texto_celda as _cell_str
from period_ops._comun import excel_row_str
from stages.session_log import silenciar_hilo_actual

# Una sola entrada (la última firma calculada); la API la consulta desde varios hilos.
_RECEPCION_VIVA_CACHE: dict[tuple, Any] = {}
_CACHE_LOCK = threading.Lock()


def _glosa_xml_viva(row_obj: Any, month_path: str) -> str:
    """Glosa del XML en disco si hay archivo; si no, columna del Excel."""
    from stages.stage3.revision_core import extraer_datos_xml, glosa_xml_de_fila

    archivo = _cell_str(row_obj.get("archivo_xml") if hasattr(row_obj, "get") else "")
    if archivo and month_path:
        path = os.path.join(month_path, archivo)
        if os.path.isfile(path):
            datos = extraer_datos_xml(path)
            if "error" not in datos:
                glosa = str(datos.get("descripcionLinea", "") or "").strip()
                if glosa:
                    return glosa
    return glosa_xml_de_fila(row_obj, month_path)


def recepcion_efectivo_fila(
    row_obj: Any, df_columns: Any, month_path: str
) -> tuple[str, str, bool, str, str]:
    """(estado Excel, estado efectivo, glosa coincide, glosa XML usada, modo coincidencia)."""
    from stages.stage3.revision_core import clasificar_coincidencia_glosa

    glosa_pedida = excel_row_str(row_obj, df_columns, "GLOSA")
    glosa_xml = _glosa_xml_viva(row_obj, month_path)
    glosa_match_mode = "exacta" if not glosa_xml else clasificar_coincidencia_glosa(glosa_pedida, glosa_xml)
    glosa_xml_coincide = glosa_match_mode != "distinta"
    estado_rx = excel_row_str(row_obj, df_columns, "Estado_Recepcion")
    if estado_rx.upper() == "RECIBIDO" and glosa_xml and not glosa_xml_coincide:
        estado_efectivo = "RECIBIDO CON ERROR"
    else:
        estado_efectivo = estado_rx
    return estado_rx, estado_efectivo, glosa_xml_coincide, glosa_xml, glosa_match_mode


class _AvancePreviewUI:
    def log(self, *_args, **_kwargs) -> None:
        return None

    def progress(self, *_args, **_kwargs) -> None:
        return None

    def table(self, *_args, **_kwargs) -> None:
        return None

    def emit(self, *_args, **_kwargs) -> None:
        return None

    def header(self, *_args, **_kwargs) -> None:
        return None


def _folio_desde_archivo(nombre: str) -> str:
    base = os.path.splitext(os.path.basename(str(nombre or "")))[0]
    if "-" in base:
        return base.rsplit("-", 1)[-1]
    if "_" in base:
        return base.rsplit("_", 1)[-1]
    return ""


def _boleta_llego_sin_calce(observacion: str, descartes: str) -> bool:
    texto = str(observacion or "").strip().lower()
    if texto.startswith("aún no recibimos") or texto.startswith("aun no recibimos"):
        return False
    return texto.startswith("recibimos") or bool(str(descartes or "").strip())


def _firma_boletas_mes(month_path: str) -> tuple:
    if not os.path.isdir(month_path):
        return ()
    items = []
    for nombre in os.listdir(month_path):
        low = nombre.lower()
        if not (low.endswith(".xml") or low.endswith(".pdf")):
            continue
        ruta = os.path.join(month_path, nombre)
        try:
            items.append((nombre, os.path.getmtime(ruta), os.path.getsize(ruta)))
        except OSError:
            items.append((nombre, 0, 0))
    return tuple(sorted(items))


def _ligar_boleta_sin_calce(df, month_path: str):
    """Si la boleta llegó pero no calzó, deja el archivo visible en esa fila."""
    from stages.stage3.revision_core import extraer_datos_xml, normalizar_rut_con_dv

    if "archivo_xml" not in df.columns:
        df["archivo_xml"] = ""
    usados = {_cell_str(valor) for valor in df["archivo_xml"] if _cell_str(valor)}
    libres = [
        nombre
        for nombre in os.listdir(month_path)
        if nombre.lower().endswith(".xml")
        and nombre.lower().startswith("bhe_")
        and nombre not in usados
    ]
    for idx, fila in df.iterrows():
        if _cell_str(fila.get("Estado_Recepcion")).upper() != "RECIBIDO CON ERROR":
            continue
        if _cell_str(fila.get("archivo_xml")):
            continue
        rut = normalizar_rut_con_dv(fila.get("RUT_SIN_DV") or fila.get("EMPLID"))
        elegido = ""
        for nombre in libres:
            datos = extraer_datos_xml(os.path.join(month_path, nombre))
            if "error" in datos:
                continue
            if normalizar_rut_con_dv(datos.get("rutEmisor")) == rut:
                elegido = nombre
                break
        if elegido:
            df.at[idx, "archivo_xml"] = elegido
            libres.remove(elegido)
    return df


def _completar_xml_desde_archivo(df, month_path: str):
    from stages.stage3.revision_core import extraer_datos_xml

    if "archivo_xml" not in df.columns:
        return df
    for col in (
        "numeroBoleta_XML",
        "descripcionLinea_XML",
        "totalHonorarios_XML",
        "rutEmisorCompleto_XML",
        "rutReceptorCompleto_XML",
    ):
        if col not in df.columns:
            df[col] = ""
        df[col] = df[col].astype(object)
    for idx, fila in df.iterrows():
        archivo = _cell_str(fila.get("archivo_xml"))
        if not archivo:
            continue
        ruta = os.path.join(month_path, archivo)
        if not os.path.isfile(ruta):
            continue
        if not _cell_str(fila.get("numeroBoleta_XML")):
            df.at[idx, "numeroBoleta_XML"] = _folio_desde_archivo(archivo)
        datos = extraer_datos_xml(ruta)
        if "error" in datos:
            continue
        if not _cell_str(fila.get("descripcionLinea_XML")):
            df.at[idx, "descripcionLinea_XML"] = str(datos.get("descripcionLinea") or "")
        if not _cell_str(fila.get("totalHonorarios_XML")) and datos.get("totalHonorarios") is not None:
            df.at[idx, "totalHonorarios_XML"] = datos.get("totalHonorarios")
        if not _cell_str(fila.get("rutEmisorCompleto_XML")):
            df.at[idx, "rutEmisorCompleto_XML"] = str(datos.get("rutEmisor") or "")
        if not _cell_str(fila.get("rutReceptorCompleto_XML")):
            receptor = f"{datos.get('rutReceptor') or ''}-{datos.get('dvReceptor') or ''}".strip("-")
            df.at[idx, "rutReceptorCompleto_XML"] = receptor
    return df


def aplicar_recepcion_viva(df, month_path: str):
    """Mientras el paso 3 no dejó marca, Avance refleja las boletas que ya están en la carpeta."""
    from stages.stage3 import revision_core as core

    if df is None or not os.path.isdir(month_path):
        return df
    xmls = [
        nombre
        for nombre in os.listdir(month_path)
        if nombre.lower().endswith(".xml") and nombre.lower().startswith("bhe_")
    ]
    if not xmls:
        return df

    trabajo = df.copy()
    for col in ("Estado_Recepcion", "Observaciones", "Observacion_Descartes", "archivo_xml"):
        if col not in trabajo.columns:
            trabajo[col] = ""
        trabajo[col] = trabajo[col].map(_cell_str)
    estados = trabajo["Estado_Recepcion"].map(_cell_str).str.upper()
    if not bool(((estados == "") | (estados == "NO RECIBIDO")).any()):
        return _completar_xml_desde_archivo(trabajo, month_path)

    cols_firma = [c for c in ("RUT_SIN_DV", "EMPLID", "RUT RAZON", "CUS_TOT_HON", "GLOSA", "Estado_Recepcion") if c in trabajo.columns]
    firma_filas = tuple(
        tuple(_cell_str(valor) for valor in fila)
        for fila in trabajo[cols_firma].itertuples(index=False, name=None)
    ) if cols_firma else ()
    firma = (month_path, _firma_boletas_mes(month_path), firma_filas)
    with _CACHE_LOCK:
        cached = _RECEPCION_VIVA_CACHE.get(firma)
        if cached is not None:
            return cached.copy()

    try:
        with silenciar_hilo_actual():
            preview, _stats = core.procesar_filas(trabajo, month_path, _AvancePreviewUI())
    except Exception:
        return trabajo

    for idx, fila in trabajo.iterrows():
        estado_excel = _cell_str(fila.get("Estado_Recepcion")).upper()
        if estado_excel not in {"", "NO RECIBIDO"}:
            continue
        if idx not in preview.index:
            continue
        vivo = preview.loc[idx]
        estado_vivo = _cell_str(vivo.get("Estado_Recepcion")).upper()
        obs = _cell_str(vivo.get("Observaciones"))
        descartes = _cell_str(vivo.get("Observacion_Descartes"))
        archivo = _cell_str(vivo.get("archivo_xml"))
        if estado_vivo in {"RECIBIDO", "RECIBIDO CON ERROR"}:
            trabajo.at[idx, "Estado_Recepcion"] = estado_vivo
            trabajo.at[idx, "Observaciones"] = obs
            trabajo.at[idx, "Observacion_Descartes"] = descartes
            trabajo.at[idx, "archivo_xml"] = archivo
        elif estado_excel == "" and _boleta_llego_sin_calce(obs, descartes):
            trabajo.at[idx, "Estado_Recepcion"] = "RECIBIDO CON ERROR"
            trabajo.at[idx, "Observaciones"] = obs
            trabajo.at[idx, "Observacion_Descartes"] = descartes
            trabajo.at[idx, "archivo_xml"] = archivo
        elif estado_excel == "":
            trabajo.at[idx, "Estado_Recepcion"] = ""
            trabajo.at[idx, "Observaciones"] = ""
            trabajo.at[idx, "Observacion_Descartes"] = ""
            trabajo.at[idx, "archivo_xml"] = ""

    trabajo = _ligar_boleta_sin_calce(trabajo, month_path)
    trabajo = _completar_xml_desde_archivo(trabajo, month_path)
    with _CACHE_LOCK:
        _RECEPCION_VIVA_CACHE.clear()
        _RECEPCION_VIVA_CACHE[firma] = trabajo.copy()
    return trabajo
