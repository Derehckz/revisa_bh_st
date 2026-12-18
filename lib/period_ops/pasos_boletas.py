"""Plazos de recepción/recordatorio y avance de las boletas del mes."""
from __future__ import annotations

import os
from typing import Any

import inbox_gaps
from domain.cells import texto_celda as _cell_str
from period_ops._comun import month_dir


def plazo_recepcion_abierto(year: int | str, month: str) -> bool:
    """True mientras todavía pueden llegar boletas del período."""
    try:
        from datetime import datetime

        from period_mail_config import get_deadlines
        from plazo_correo import parse_fecha

        plazos = get_deadlines(year, month)
        fecha = parse_fecha(plazos.get("fecha_limite_recepcion"))
        if fecha is None:
            return True
        hora = str(plazos.get("horario_recepcion") or "23:59").strip()
        partes = hora.split(":")
        hh = int(partes[0]) if partes and partes[0].isdigit() else 23
        mm = int(partes[1]) if len(partes) > 1 and partes[1].isdigit() else 59
        limite = fecha.replace(hour=hh, minute=mm)
        return datetime.now() <= limite
    except Exception:
        return True


def plazo_recordatorio_cumplido(year: int | str, month: str) -> bool:
    """True cuando ya corresponde enviar recordatorios."""
    try:
        from datetime import datetime

        from period_mail_config import get_deadlines
        from plazo_correo import parse_fecha

        plazos = get_deadlines(year, month)
        fecha = parse_fecha(plazos.get("fecha_limite_recordatorio"))
        if fecha is None:
            return False
        hora = str(plazos.get("horario_recordatorio") or "09:00").strip()
        partes = hora.split(":")
        hh = int(partes[0]) if partes and partes[0].isdigit() else 9
        mm = int(partes[1]) if len(partes) > 1 and partes[1].isdigit() else 0
        limite = fecha.replace(hour=hh, minute=mm)
        return datetime.now() >= limite
    except Exception:
        return False


def avance_pasos_boletas(year: int | str, month: str) -> dict[str, Any]:
    """Cuenta lo que ya quedó hecho en recepción, extracción y correo de recepción."""
    info = {
        "total": 0,
        "recibidos": 0,
        "faltan": 0,
        "paso2": False,
        "paso3": False,
        "paso4": False,
        "paso5": False,
        "extraccion_pendiente": 0,
        "correo_recepcion_pendiente": 0,
        "plazo_abierto": plazo_recepcion_abierto(year, month),
    }
    month_path = month_dir(year, month)
    if os.path.isdir(month_path):
        info["paso2"] = any(
            name.lower().endswith(".xml") and name.lower().startswith("bhe_")
            for name in os.listdir(month_path)
        )
    solicitud = os.path.join(month_path, "Solicitud.xlsx")
    if not os.path.isfile(solicitud):
        return info
    try:
        import pandas as pd

        df = pd.read_excel(solicitud, sheet_name=0, engine="openpyxl")
    except Exception:
        return info
    info["total"] = int(len(df))
    if info["total"] == 0:
        return info

    def _col(name: str):
        if name not in df.columns:
            return [""] * len(df)
        return [_cell_str(v) for v in df[name].tolist()]

    estados = [v.upper() for v in _col("Estado_Recepcion")]
    obs_xml = [v.lower() for v in _col("Observaciones_XML")]
    correos = [v.lower() for v in _col("Correo_Recepcion_Enviado")]
    archivos = _col("archivo_xml")
    info["paso3"] = any(estados)
    info["paso4"] = any(obs_xml)
    info["paso5"] = any("enviado" in c for c in correos)
    recibidos = 0
    for i, estado in enumerate(estados):
        recibido = estado in {"RECIBIDO", "RECIBIDO CON ERROR"}
        if recibido:
            recibidos += 1
            if "datos extraídos ok" not in obs_xml[i] and "datos extraidos ok" not in obs_xml[i]:
                info["extraccion_pendiente"] += 1
            if "enviado" not in correos[i]:
                info["correo_recepcion_pendiente"] += 1
        elif not estado and archivos[i]:
            # Antes del paso 3, un XML ligado ya cuenta como boleta llegada.
            recibidos += 1
    if not info["paso3"]:
        # Sin marca oficial, las filas sin archivo siguen faltando.
        info["faltan"] = max(0, info["total"] - recibidos)
        info["recibidos"] = recibidos
    else:
        info["recibidos"] = recibidos
        info["faltan"] = max(0, info["total"] - recibidos)
    return info


def recordatorios_pendientes(year: int | str, month: str) -> int:
    """NO RECIBIDO que todavía no tienen recordatorio ni aviso del paso 5."""
    solicitud = os.path.join(month_dir(year, month), "Solicitud.xlsx")
    if not os.path.isfile(solicitud):
        return 0
    try:
        import pandas as pd
        import reminder_policy

        df = pd.read_excel(solicitud, sheet_name=0, engine="openpyxl")
    except Exception:
        return 0
    if "Estado_Recepcion" not in df.columns:
        return 0
    if "Recordatorios Enviados" not in df.columns:
        df["Recordatorios Enviados"] = 0
    return int(
        len(
            reminder_policy.indices_recordatorio(
                df,
                "Estado_Recepcion",
                "Recordatorios Enviados",
                force_resend=False,
            )
        )
    )


def inbox_gaps_scan(
    year: int | str,
    month: str,
    *,
    fecha_inicio: str | None = None,
    fecha_fin: str | None = None,
) -> dict[str, Any]:
    """Huecos Inbox↔carpeta para filas NO RECIBIDO (detector Maass)."""
    return inbox_gaps.detectar_huecos_inbox(
        year,
        month,
        fecha_inicio=fecha_inicio,
        fecha_fin=fecha_fin,
    )
