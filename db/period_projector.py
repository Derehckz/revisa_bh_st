"""Proyector idempotente por período: DataFrame -> estado canónico en DB."""
from __future__ import annotations

from collections.abc import Iterable
from typing import Any

import pandas as pd

from db import boleta_repository, file_repository
from db.key_builder import build_boleta_key
from db.state_projection import (
    _norm,
    classify_mail_recepcion_status,
    classify_recepcion_status,
    classify_xml_status,
)


def project_solicitud_rows(
    *,
    year: int,
    month_num: int,
    month_name: str,
    rows: Iterable[dict[str, Any]],
) -> dict[str, int]:
    periodo_id = file_repository.get_or_create_periodo(
        anio=year,
        mes_num=month_num,
        mes_nombre=month_name,
    )
    if periodo_id is None:
        return {"projected": 0, "failed": 0}

    projected = 0
    failed = 0
    for row in rows:
        recepcion_status, reason, glosa_mode = classify_recepcion_status(row)
        xml_status = classify_xml_status(row)
        mail_recepcion_status = classify_mail_recepcion_status(row)
        ok = boleta_repository.upsert_boleta_recepcion(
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
            xml_status=xml_status,
            mail_recepcion_status=mail_recepcion_status,
            glosa_match_mode=glosa_mode,
            effective_status_reason=reason,
            solicitud_row=row,
            empl_rcd=str(row.get("EMPL_RCD", "")).strip() or None,
        )
        if ok:
            projected += 1
        else:
            failed += 1
    return {"projected": projected, "failed": failed}


def project_solicitud_file(path: str, *, year: int, month_name: str) -> dict[str, int]:
    """Proyecta el Solicitud.xlsx vivo a la base, para que Avance no quede atrás."""
    import config

    month_num = config.MESES_ES.index(month_name) + 1 if month_name in config.MESES_ES else 0
    if month_num < 1 or not path:
        return {"projected": 0, "failed": 0}
    df = pd.read_excel(path, sheet_name=0, engine="openpyxl")
    return project_dataframe(year=year, month_num=month_num, month_name=month_name, df=df)


def project_dataframe(
    *,
    year: int,
    month_num: int,
    month_name: str,
    df: pd.DataFrame,
) -> dict[str, int]:
    if df is None or df.empty:
        return {"projected": 0, "failed": 0}
    rows = [r.to_dict() for _, r in df.iterrows()]
    return project_solicitud_rows(
        year=year,
        month_num=month_num,
        month_name=month_name,
        rows=rows,
    )
