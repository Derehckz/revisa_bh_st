"""Proyector idempotente por período: DataFrame -> estado canónico en DB."""
from __future__ import annotations

from collections.abc import Iterable
from typing import Any

import pandas as pd

from db import boleta_repository, file_repository
from domain.periods import mes_numero
from db.key_builder import build_boleta_key
from db.state_projection import (
    _norm,
    classify_mail_recepcion_status,
    classify_recepcion_status,
    classify_xml_status,
)


def registro_de_fila(periodo_id: int, row: dict[str, Any]) -> dict[str, Any]:
    """Lo que la proyección guarda de una fila de la Solicitud."""
    recepcion_status, reason, glosa_mode = classify_recepcion_status(row)
    return dict(
        periodo_id=periodo_id,
        boleta_key=build_boleta_key(row),
        emplid=str(row.get("EMPLID", "")).strip() or None,
        rut_sin_dv=str(row.get("RUT_SIN_DV", "")).strip() or None,
        rut_razon=str(row.get("RUT RAZON", "")).strip() or None,
        estado_recepcion=_norm(row.get("Estado_Recepcion")) or None,
        observaciones_recepcion=_norm(row.get("Observaciones")) or None,
        glosa=_norm(row.get("GLOSA")) or None,
        monto_bruto=row.get("CUS_TOT_HON", None),
        archivo_xml=_norm(row.get("archivo_xml")) or None,
        recepcion_status=recepcion_status,
        xml_status=classify_xml_status(row),
        mail_recepcion_status=classify_mail_recepcion_status(row),
        glosa_match_mode=glosa_mode,
        effective_status_reason=reason,
        solicitud_row=row,
        empl_rcd=str(row.get("EMPL_RCD", "")).strip() or None,
    )


def revisar_filas(*, year: int, month_name: str, rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Sin escribir: ids de las boletas de cada fila y cuántas filas no calzan con la base."""
    periodo_id = file_repository.periodo_id_para(year, month_name)
    if periodo_id is None:
        return {"ids": [], "desvios": len(rows)}
    return boleta_repository.revisar_recepciones(periodo_id, [registro_de_fila(periodo_id, r) for r in rows])


def project_solicitud_rows(
    *,
    year: int,
    month_num: int,
    month_name: str,
    rows: Iterable[dict[str, Any]],
    ids_out: list[int] | None = None,
) -> dict[str, int]:
    periodo_id = file_repository.get_or_create_periodo(
        anio=year,
        mes_num=month_num,
        mes_nombre=month_name,
    )
    if periodo_id is None:
        return {"projected": 0, "failed": 0}

    registros = [registro_de_fila(periodo_id, row) for row in rows]
    resultado = boleta_repository.proyectar_recepciones(periodo_id, registros)
    if ids_out is not None:
        ids_out.extend(i for i in resultado["ids"] if i is not None)
    return {"projected": resultado["projected"], "failed": resultado["failed"]}


def project_solicitud_file(
    path: str,
    *,
    year: int,
    month_name: str,
    ids_out: list[int] | None = None,
) -> dict[str, int]:
    """Proyecta el Solicitud.xlsx vivo a la base, para que Avance no quede atrás."""

    month_num = mes_numero(month_name)
    if month_num < 1 or not path:
        return {"projected": 0, "failed": 0}
    df = pd.read_excel(path, sheet_name=0, engine="openpyxl")
    return project_dataframe(
        year=year, month_num=month_num, month_name=month_name, df=df, ids_out=ids_out
    )


def project_dataframe(
    *,
    year: int,
    month_num: int,
    month_name: str,
    df: pd.DataFrame,
    ids_out: list[int] | None = None,
) -> dict[str, int]:
    if df is None or df.empty:
        return {"projected": 0, "failed": 0}
    rows = [r.to_dict() for _, r in df.iterrows()]
    return project_solicitud_rows(
        year=year,
        month_num=month_num,
        month_name=month_name,
        rows=rows,
        ids_out=ids_out,
    )
