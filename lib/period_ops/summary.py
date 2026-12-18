"""KPIs del período (Excel o base, según la precedencia de lectura)."""
from __future__ import annotations

import logging
import os
from typing import Any

import read_precedence
from period_ops._comun import month_dir

_LOG = logging.getLogger(__name__)


def period_summary(year: int | str, month: str) -> dict[str, Any]:
    """KPIs operativos del período (precedencia en ``read_precedence``: la base manda)."""
    month_path = month_dir(year, month)
    summary: dict[str, Any] = {
        "year": int(year) if str(year).isdigit() else year,
        "month": month,
        "month_dir": month_path,
        "solicitud_exists": False,
        "total_rows": 0,
        "recibidos": 0,
        "no_recibidos": 0,
        "xml_files_in_month": 0,
        "pdf_files_in_month": 0,
    }
    if not os.path.isdir(month_path):
        # Aun sin carpeta local, intentamos devolver KPIs desde BD.
        if read_precedence.bd_manda():
            return _period_summary_from_db(year, month) or summary
        return summary

    summary["xml_files_in_month"] = len(
        [f for f in os.listdir(month_path) if f.lower().endswith(".xml")]
    )
    summary["pdf_files_in_month"] = len(
        [f for f in os.listdir(month_path) if f.lower().endswith(".pdf")]
    )
    if read_precedence.bd_manda():
        from_db = _period_summary_from_db(year, month)
        if from_db is not None:
            # Conserva métricas de archivos en carpeta para contexto operativo.
            from_db["xml_files_in_month"] = summary["xml_files_in_month"]
            from_db["pdf_files_in_month"] = summary["pdf_files_in_month"]
            return from_db

    solicitud = os.path.join(month_path, "Solicitud.xlsx")
    if not os.path.isfile(solicitud):
        return summary

    summary["solicitud_exists"] = True
    try:
        import pandas as pd

        df = pd.read_excel(solicitud, sheet_name=0, engine="openpyxl")
        summary["total_rows"] = int(len(df))
        if "Estado_Recepcion" in df.columns:
            vc = df["Estado_Recepcion"].astype(str).str.upper().str.strip()
            summary["recibidos"] = int(vc.isin({"RECIBIDO", "RECIBIDO CON ERROR"}).sum())
            summary["no_recibidos"] = int((vc == "NO RECIBIDO").sum())
    except Exception as e:
        summary["read_error"] = str(e)
    return summary


def _period_summary_from_db(year: int | str, month: str) -> dict[str, Any] | None:
    """KPIs de período directamente desde PostgreSQL."""
    from sqlalchemy import func, select
    from sqlalchemy.exc import SQLAlchemyError

    from db.models import Boleta, BoletaXmlData, Periodo
    from db.session import SessionLocal

    month_norm = str(month or "").strip().capitalize()
    try:
        year_int = int(year)
    except (TypeError, ValueError):
        return None
    month_path = month_dir(year, month)
    base = {
        "year": year_int,
        "month": month,
        "month_dir": month_path,
        "solicitud_exists": os.path.isfile(os.path.join(month_path, "Solicitud.xlsx")),
        "total_rows": 0,
        "recibidos": 0,
        "no_recibidos": 0,
        "xml_files_in_month": 0,
        "pdf_files_in_month": 0,
    }
    try:
        with SessionLocal() as session:
            periodo = session.execute(
                select(Periodo).where(Periodo.anio == year_int, Periodo.mes_nombre == month_norm)
            ).scalar_one_or_none()
            if periodo is None:
                return None
            total = session.execute(
                select(func.count(Boleta.id)).where(Boleta.periodo_id == periodo.id)
            ).scalar_one()
            recibidos = session.execute(
                select(func.count(Boleta.id)).where(
                    Boleta.periodo_id == periodo.id,
                    func.coalesce(Boleta.estado_recepcion, "").in_(["RECIBIDO", "RECIBIDO CON ERROR"]),
                )
            ).scalar_one()
            no_recibidos = session.execute(
                select(func.count(Boleta.id)).where(
                    Boleta.periodo_id == periodo.id,
                    func.coalesce(Boleta.estado_recepcion, "") == "NO RECIBIDO",
                )
            ).scalar_one()
            xml_count = session.execute(
                select(func.count(BoletaXmlData.id))
                .join(Boleta, BoletaXmlData.boleta_id == Boleta.id)
                .where(Boleta.periodo_id == periodo.id)
            ).scalar_one()
            total_rows = int(total or 0)
            return {
                **base,
                "total_rows": total_rows,
                "recibidos": int(recibidos or 0),
                "no_recibidos": int(no_recibidos or 0),
                "xml_files_in_month": int(xml_count or 0),
                "solicitud_exists": total_rows > 0,
            }
    except SQLAlchemyError as exc:
        _LOG.exception("Error de base de datos en _period_summary_from_db")
        base["read_error"] = str(exc)
        return base
