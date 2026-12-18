"""Etapa 6 — filtro y formato de la hoja «Resumen Boletas» (informe final)."""
from __future__ import annotations

import pandas as pd
from sqlalchemy import select

import utils
from db.models import Boleta, BoletaXmlData, Periodo
from db.session import SessionLocal
from domain import institutions
from domain.money import folio as _folio_norm

HOJA_RESUMEN = "Resumen Boletas"
COLUMNAS_RESUMEN = [
    "RUT", "Nombre Docente", "Reg empleo", "LOCATION", "INS", "Nombre Sede",
    "N° Boleta", "Tipo Doc", "Tipo de Pago", "Fecha emisión", "Monto Bruto",
]

_location_code = institutions.codigo_location


def obtener_ins(location):
    """Etiqueta del informe: 'IPS' (508), 'CFT' (114) o ''."""
    return institutions.etiqueta_informe(location)


def obtener_nombre_sede(location):
    return institutions.SEDE_INFORME if institutions.por_location(location) else ""


def formatear_fecha(fecha):
    try:
        if pd.isna(fecha) or str(fecha).strip() == "":
            return ""
        fecha_str = str(int(fecha)).strip()
        if len(fecha_str) == 8:
            anio = fecha_str[0:4]
            mes = fecha_str[4:6]
            dia = fecha_str[6:8]
            return f"{dia}/{mes}/{anio}"
        else:
            return ""
    except (ValueError, TypeError):
        return ""

def determinar_tipo_pago(observacion):
    obs = str(observacion).strip().upper()
    if "OK; OJO ES PROVISIONADO" in obs:
        return "Boleta Pago Provisionado"
    elif "OK" in obs:
        return "Boleta Pago Normal"
    else:
        return ""


def _normalizar_obs_xml(valor) -> str:
    s = str(valor or "").strip().upper()
    for a, b in (("Á", "A"), ("É", "E"), ("Í", "I"), ("Ó", "O"), ("Ú", "U")):
        s = s.replace(a, b)
    return s


def fila_incluible_en_informe_final(fila, ruta_mes: str | None = None) -> tuple[bool, str]:
    """
    Solo boletas válidas para pago/informe:
    - extracción XML OK
    - Estado_Recepcion = RECIBIDO (no error / no pendiente)
    - glosa del XML coincide con la solicitada (tolerancias de formato)
    """
    from stages.stage3.revision_core import glosa_recibida_es_valida

    if _normalizar_obs_xml(fila.get("Observaciones_XML", "")) != "DATOS EXTRAIDOS OK":
        return False, "extraccion_xml"

    estado = str(fila.get("Estado_Recepcion", "") or "").strip().upper()
    if estado != "RECIBIDO":
        if estado == "RECIBIDO CON ERROR":
            return False, "recibido_con_error"
        if estado == "NO RECIBIDO":
            return False, "no_recibido"
        if not estado:
            return False, "sin_estado"
        return False, "estado_no_valido"

    if not glosa_recibida_es_valida(fila, ruta_mes):
        return False, "glosa_incorrecta"

    return True, "ok"


def filtrar_filas_informe_final(df_hoja: pd.DataFrame, ruta_mes: str | None = None):
    """Devuelve (df_incluido, conteo_exclusiones)."""
    if df_hoja is None or df_hoja.empty:
        return df_hoja.copy() if df_hoja is not None else pd.DataFrame(), {}

    mask = []
    exclusiones: dict[str, int] = {}
    for _, fila in df_hoja.iterrows():
        ok, reason = fila_incluible_en_informe_final(fila, ruta_mes)
        mask.append(ok)
        if not ok:
            exclusiones[reason] = exclusiones.get(reason, 0) + 1
    return df_hoja[pd.Series(mask, index=df_hoja.index)].copy(), exclusiones


def _digits_only(value) -> str:
    return "".join(ch for ch in str(value or "") if ch.isdigit())


def _periodo_id_db(anio: int, mes: str) -> int | None:
    with SessionLocal() as session:
        row = session.execute(
            select(Periodo.id).where(
                Periodo.anio == int(anio),
                Periodo.mes_nombre == str(mes),
            )
        ).first()
        return int(row[0]) if row else None


def filtrar_filas_informe_final_db(df_hoja: pd.DataFrame, *, anio: int, mes: str):
    """
    Filtro canónico desde DB (fuente de verdad):
    - recepcion_status = RECIBIDO_OK
    - xml_status = OK
    - glosa_match_mode != distinta
    """
    periodo_id = _periodo_id_db(anio, mes)
    if periodo_id is None:
        return pd.DataFrame(), {"sin_periodo_db": len(df_hoja)}

    with SessionLocal() as session:
        rows = session.execute(
            select(
                Boleta.emplid,
                BoletaXmlData.numero_boleta,
            )
            .join(BoletaXmlData, BoletaXmlData.boleta_id == Boleta.id)
            .where(
                Boleta.periodo_id == periodo_id,
                Boleta.recepcion_status == "RECIBIDO_OK",
                Boleta.xml_status == "OK",
                (Boleta.glosa_match_mode.is_(None) | (Boleta.glosa_match_mode != "distinta")),
            )
        ).all()
    include_keys = {
        (_digits_only(emplid), _folio_norm(numero))
        for emplid, numero in rows
        if _digits_only(emplid) and _folio_norm(numero)
    }

    if not include_keys:
        return df_hoja.iloc[0:0].copy(), {"db_sin_boletas_validas": len(df_hoja)}

    keep_mask = []
    exclusiones: dict[str, int] = {}
    for _, fila in df_hoja.iterrows():
        key = (_digits_only(fila.get("EMPLID", "")), _folio_norm(fila.get("numeroBoleta_XML", "")))
        ok = key in include_keys
        keep_mask.append(ok)
        if not ok:
            exclusiones["excluida_por_estado_db"] = exclusiones.get("excluida_por_estado_db", 0) + 1

    return df_hoja[pd.Series(keep_mask, index=df_hoja.index)].copy(), exclusiones


def formatear_tipo_doc(valor):
    try:
        v = float(valor)
        if v == 14.5:
            return "BER( 14,50% )"
        elif v == 17.5:
            return "BR( 17,50% )"
        else:
            return str(valor)
    except (ValueError, TypeError):
        return str(valor)
    
def formatear_rut(rut):
    rut_str = str(rut).strip()
    if len(rut_str) == 9:
        rut_str = "0" + rut_str
    if rut_str[-1:].lower() == 'k':
        rut_str = rut_str[:-1] + 'K'
    return rut_str


def filtrar_para_informe(df_hoja: pd.DataFrame, *, anio: int, mes: str, ruta_mes: str, ui) -> tuple[pd.DataFrame, dict]:
    """Filtro canónico de la base; si la base aún no tiene el período (o falla), reglas locales sobre el Excel."""
    try:
        df_filtrado, exclusiones = filtrar_filas_informe_final_db(df_hoja, anio=anio, mes=mes)
        if df_filtrado.empty and exclusiones and (
            "sin_periodo_db" in exclusiones or "db_sin_boletas_validas" in exclusiones
        ):
            ui.log("DB aún sin datos canónicos para el período; se usa filtro local de respaldo.", level="warning")
            df_filtrado, exclusiones = filtrar_filas_informe_final(df_hoja, ruta_mes)
    except Exception as e:
        ui.log(f"No se pudo usar filtro canónico DB ({e}); se usa filtro local.", level="warning")
        df_filtrado, exclusiones = filtrar_filas_informe_final(df_hoja, ruta_mes)
    try:
        df_local, _excl_local = filtrar_filas_informe_final(df_hoja, ruta_mes)
        if len(df_filtrado) < len(df_local):
            ui.log(
                f"La base de datos acepta {len(df_filtrado)} boleta(s) y el Excel {len(df_local)}. "
                "Faltan datos XML en la base; vuelve a ejecutar el paso 4 antes de confiar en el informe.",
                level="warning",
            )
    except Exception:
        pass
    return df_filtrado, exclusiones


def construir_resumen(df_filtrado: pd.DataFrame) -> pd.DataFrame:
    datos = []
    for _, fila in df_filtrado.iterrows():
        datos.append({
            "RUT": formatear_rut(fila.get("EMPLID", "")),
            "Nombre Docente": fila.get("NAME", ""),
            "Reg empleo": fila.get("EMPL_RCD", ""),
            "LOCATION": fila.get("LOCATION", ""),
            "INS": obtener_ins(fila.get("LOCATION", "")),
            "Nombre Sede": obtener_nombre_sede(fila.get("LOCATION", "")),
            "N° Boleta": fila.get("numeroBoleta_XML", ""),
            "Tipo Doc": formatear_tipo_doc(fila.get("porcentajeImpuesto_XML", "")),
            "Tipo de Pago": determinar_tipo_pago(fila.get("Observaciones", "")),
            "Fecha emisión": formatear_fecha(fila.get("fechaBoleta_XML", "")),
            "Monto Bruto": fila.get("totalHonorarios_XML", ""),
        })
    return pd.DataFrame(datos, columns=COLUMNAS_RESUMEN)


def guardar_resumen(ruta_excel: str, df_resumen: pd.DataFrame) -> None:
    """Reescribe Solicitud.xlsx con la hoja «Resumen Boletas» nueva (escritura atómica)."""
    hojas = pd.read_excel(ruta_excel, sheet_name=None, engine="openpyxl")
    hojas[HOJA_RESUMEN] = df_resumen

    def _writer(tmp_path):
        with pd.ExcelWriter(tmp_path, engine="openpyxl", mode="w") as writer:
            for nombre_hoja, df_hoja in hojas.items():
                df_hoja.to_excel(writer, index=False, sheet_name=nombre_hoja)

    utils.atomic_excel_write(ruta_excel, _writer)
