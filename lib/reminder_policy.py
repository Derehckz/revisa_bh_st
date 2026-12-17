"""Política de recordatorios para script 1 (reutilizable y testeable)."""
from __future__ import annotations

from typing import Any

import pandas as pd

def parse_recordatorio_count(value: Any) -> int:
    try:
        if pd.isna(value):
            return 0
        as_int = int(float(str(value).strip()))
        return max(0, as_int)
    except (TypeError, ValueError):
        return 0


def _estado_norm(series: pd.Series) -> pd.Series:
    return series.astype(str).str.lower().str.strip()


def aviso_recepcion_ya_enviado(row: Any) -> bool:
    """True si el paso 5 ya avisó el estado de recepción actual de la fila."""
    try:
        from stages.stage5 import mail as mail_ops
    except Exception:
        return False
    marker = row.get("Correo_Recepcion_Enviado", "") if hasattr(row, "get") else ""
    if not mail_ops._is_sent_marker(marker):
        return False
    return bool(mail_ops.correo_recepcion_cubierto(row))


def fila_con_recordatorio(row: Any, columna_recordatorios: str = "Recordatorios Enviados") -> bool:
    """Recordatorio del paso 1, o aviso de recepción ya enviado a un NO RECIBIDO."""
    if parse_recordatorio_count(row.get(columna_recordatorios, 0) if hasattr(row, "get") else 0) > 0:
        return True
    estado = str(row.get("Estado_Recepcion", "") if hasattr(row, "get") else "").strip().lower()
    if "no" not in estado or "recibido" not in estado:
        return False
    try:
        from stages.stage5 import mail as mail_ops

        if mail_ops.clasificar_reenvio_tipo(row) != "recordatorio":
            return False
    except Exception:
        return False
    return aviso_recepcion_ya_enviado(row)


def indices_recordatorio(
    df: pd.DataFrame,
    columna_estado: str,
    columna_recordatorios: str,
    *,
    force_resend: bool,
) -> pd.Index:
    """Filas NO RECIBIDO que todavía no recibieron recordatorio ni aviso del paso 5."""
    estado_col = _estado_norm(df[columna_estado])
    mask = estado_col.str.contains(r"no\s*recibido", na=False)
    if force_resend:
        return df[mask].index
    pendientes = []
    for idx, row in df[mask].iterrows():
        if aviso_recepcion_ya_enviado(row):
            continue
        pendientes.append(idx)
    return pd.Index(pendientes)


def resumen_recordatorios(
    df: pd.DataFrame,
    columna_estado: str,
    columna_recordatorios: str,
) -> dict[str, int]:
    """Conteos para tabla de consola de recordatorios."""
    estado_col = _estado_norm(df[columna_estado])
    no_recibido_mask = estado_col.str.contains(r"no\s*recibido", na=False)
    ya_avisados = df.apply(
        lambda row: fila_con_recordatorio(row, columna_recordatorios),
        axis=1,
    )
    cand_1 = int((no_recibido_mask & ~ya_avisados).sum())
    cand_reiterados = int((no_recibido_mask & ya_avisados).sum())
    return {
        "cand_1": cand_1,
        "cand_reiterados": cand_reiterados,
        "total_elegibles": cand_1 + cand_reiterados,
    }
