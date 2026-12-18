"""Importa snapshot histórico desde Solicitud.xlsx hacia PostgreSQL (dual-write bootstrap)."""
from __future__ import annotations

import argparse
import os
import sys

if __package__ is None or __package__ == "":
    _root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    _lib = os.path.join(_root, "lib")
    for _p in (_lib, _root):
        if _p not in sys.path:
            sys.path.insert(0, _p)

import pandas as pd
from sqlalchemy import func, select

from db.file_repository import get_or_create_periodo
from db.models import Boleta, BoletaXmlData, Docente
from db.period_projector import project_solicitud_rows
from db.session import SessionLocal
from domain.periods import mes_numero
import utils

BASE_REQUIRED_SOLICITUD_COLUMNS = {
    "EMPLID", "RUT_SIN_DV", "NAME", "EMPL_RCD", "HR_STATUS", "LOCATION", "RUT RAZON", "NOMBRE RAZON",
    "DireccionRazon", "LOCATION.1", "GLOSA", "DESCR", "MONTH", "YEAR", "CUS_INCIDENCIA", "CUS_MTO_CTA",
    "CUS_MTO_BONO", "CUS_MTO_DAPTO", "CUS_TOT_HON", "Email_Docente", "SEDE", "Email_DP",
    "Estado_Recepcion", "Correo Enviado",
}

OPTIONAL_XML_COLUMNS = {
    "Observaciones", "archivo_xml", "rutEmisorCompleto_XML",
    "rutReceptorCompleto_XML", "nombreReceptor_XML", "porcentajeImpuesto_XML", "totalHonorarios_XML",
    "liquidoHonorarios_XML", "impuestoHonorarios_XML", "descripcionLinea_XML", "fechaBoleta_XML",
    "numeroBoleta_XML", "Archivo_XML_Usado", "Observaciones_XML",
}


def detect_solicitud_sheet(path: str) -> str:
    with pd.ExcelFile(path, engine="openpyxl") as xls:
        for sheet in xls.sheet_names:
            df0 = pd.read_excel(xls, sheet_name=sheet, nrows=0)
            cols = set(map(str, df0.columns))
            if BASE_REQUIRED_SOLICITUD_COLUMNS.issubset(cols):
                return sheet
    raise ValueError("No se encontró hoja con columnas mínimas operativas de Solicitud.")


def _clean(value) -> str:
    if value is None:
        return ""
    s = str(value).strip()
    return "" if s.lower() == "nan" else s


def _sincronizar_docente(session, fila: dict) -> None:
    """Crea el docente si no existe y completa nombre, correo, sede y correo del DP."""
    emplid = _clean(fila.get("EMPLID"))
    rut_sin_dv = _clean(fila.get("RUT_SIN_DV"))
    nombre = _clean(fila.get("NAME"))
    email = _clean(fila.get("Email_Docente"))
    sede = _clean(fila.get("SEDE"))
    email_dp = _clean(fila.get("Email_DP"))
    docente = None
    if emplid:
        docente = session.execute(select(Docente).where(Docente.rut == emplid)).scalar_one_or_none()
    if docente is None and rut_sin_dv:
        docente = session.execute(
            select(Docente).where(Docente.rut_sin_dv == rut_sin_dv).order_by(Docente.id)
        ).scalars().first()
    if docente is None and emplid and nombre:
        docente = Docente(
            rut=emplid,
            rut_sin_dv=rut_sin_dv or None,
            nombre_completo=nombre,
            activo="true",
        )
        session.add(docente)
        session.flush()
    if docente is None:
        return
    if nombre and not (docente.nombre_completo or "").strip():
        docente.nombre_completo = nombre
    if email:
        docente.email_personal = email
    if sede and not (docente.sede or "").strip():
        docente.sede = sede
    if email_dp and not (docente.email_dp or "").strip():
        docente.email_dp = email_dp


def _contar(session, modelo, periodo_id: int) -> int:
    if modelo is Boleta:
        stmt = select(func.count(Boleta.id)).where(Boleta.periodo_id == periodo_id)
    else:
        stmt = (
            select(func.count(BoletaXmlData.id))
            .join(Boleta, Boleta.id == BoletaXmlData.boleta_id)
            .where(Boleta.periodo_id == periodo_id)
        )
    return int(session.execute(stmt).scalar() or 0)


def run_import(path: str, sheet_solicitud: str, sheet_resumen: str, anio: int, mes_nombre: str) -> dict:
    """Importa la Solicitud: sincroniza docentes y proyecta las filas con el proyector único."""
    mes_num = mes_numero(mes_nombre)
    if mes_num < 1:
        raise ValueError(f"Mes inválido: {mes_nombre}")
    periodo_id = get_or_create_periodo(anio=anio, mes_num=mes_num, mes_nombre=mes_nombre)
    if periodo_id is None:
        raise RuntimeError("No fue posible crear/obtener periodo en DB.")

    df = pd.read_excel(path, sheet_name=sheet_solicitud, engine="openpyxl")
    try:
        resumen_rows = len(pd.read_excel(path, sheet_name=sheet_resumen, engine="openpyxl"))
    except ValueError:
        resumen_rows = len(df)
    filas = [r.to_dict() for _, r in df.iterrows()]

    with SessionLocal() as session:
        boletas_antes = _contar(session, Boleta, periodo_id)
        xml_antes = _contar(session, BoletaXmlData, periodo_id)
        for fila in filas:
            _sincronizar_docente(session, fila)
        session.commit()

    proyeccion = project_solicitud_rows(year=anio, month_num=mes_num, month_name=mes_nombre, rows=filas)

    with SessionLocal() as session:
        boletas_despues = _contar(session, Boleta, periodo_id)
        xml_despues = _contar(session, BoletaXmlData, periodo_id)
    insertadas = max(boletas_despues - boletas_antes, 0)
    xml_insertados = max(xml_despues - xml_antes, 0)
    return {
        "solicitud_rows": len(df),
        "resumen_rows": resumen_rows,
        "boletas_upserted": proyeccion["projected"],
        "boletas_insertadas": insertadas,
        "boletas_actualizadas": max(proyeccion["projected"] - insertadas, 0),
        "xml_insertados": xml_insertados,
        "xml_actualizados": max(xml_despues - xml_insertados, 0),
        "errores": proyeccion["failed"],
        "errores_detalle": [],
    }


def main() -> int:
    utils.asegurar_utf8_salida()
    parser = argparse.ArgumentParser(description="Importar snapshot mensual desde Solicitud.xlsx")
    parser.add_argument("--file", required=True, help="Ruta al Solicitud.xlsx")
    parser.add_argument("--sheet-solicitud", default="AUTO", help="Hoja principal (AUTO detecta por esquema)")
    parser.add_argument("--sheet-resumen", default="Resumen Boletas", help="Hoja resumen (solo informativa)")
    parser.add_argument("--year", type=int, required=True, help="Año del período")
    parser.add_argument("--month-name", required=True, help="Nombre del mes (ej: Abril)")
    args = parser.parse_args()

    utils.print_header("IMPORT HISTORICO A DB", "Solicitud.xlsx -> PostgreSQL")
    sheet_solicitud = args.sheet_solicitud
    if sheet_solicitud.upper() == "AUTO":
        sheet_solicitud = detect_solicitud_sheet(args.file)
        utils.print_info(f"Hoja detectada automáticamente: {sheet_solicitud}")

    stats = run_import(
        path=args.file,
        sheet_solicitud=sheet_solicitud,
        sheet_resumen=args.sheet_resumen,
        anio=args.year,
        mes_nombre=args.month_name,
    )
    utils.print_table(
        "Resultado importación",
        [
            ("Filas Solicitud", stats["solicitud_rows"]),
            ("Filas Resumen", stats["resumen_rows"]),
            ("Boletas insertadas", stats["boletas_insertadas"]),
            ("Boletas actualizadas", stats["boletas_actualizadas"]),
            ("XML insertados", stats["xml_insertados"]),
            ("XML actualizados", stats["xml_actualizados"]),
            ("Errores", stats["errores"]),
        ],
    )
    if stats["errores_detalle"]:
        utils.print_warning("Se registraron errores por fila (mostrando primeros 20):")
        for item in stats["errores_detalle"]:
            utils.print_warning(f"fila={item.get('row_index')} error={item.get('error')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
