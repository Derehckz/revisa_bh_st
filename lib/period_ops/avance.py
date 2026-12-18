"""Vista Avance: filas de la Solicitud (o de la base) con estado de recepción, correos y XML."""
from __future__ import annotations

import logging
import os
from datetime import datetime
from typing import Any

import display_format as fmt
import read_precedence
from domain.cells import texto_celda as _cell_str
from domain.glosa import es_provisionado as _es_glosa_provisionado
from period_ops._comun import classify_mail_flag, excel_row_str, fila_recordatorio_recepcion, month_dir
from period_ops.recepcion_viva import aplicar_recepcion_viva, recepcion_efectivo_fila

_LOG = logging.getLogger(__name__)


def _inc_recepcion_kpi(recepcion: dict[str, int], estado_efectivo: str) -> None:
    estado = estado_efectivo.upper()
    if estado == "RECIBIDO":
        recepcion["recibido"] += 1
    elif estado == "RECIBIDO CON ERROR":
        recepcion["recibido_con_error"] += 1
    elif estado == "NO RECIBIDO":
        recepcion["no_recibido"] += 1
    elif not estado:
        recepcion["pendiente"] += 1
    else:
        recepcion["otro"] += 1


def _excel_avance_from_db(year: int | str, month: str, *, row_limit: int = 500) -> dict[str, Any] | None:
    """Vista avance desde DB canónica. Retorna None si el período no existe en DB."""
    from sqlalchemy import select
    from sqlalchemy.exc import SQLAlchemyError

    from db.models import Boleta, BoletaXmlData, Docente, Institucion, Periodo
    from db.period_label import normalizar_mes
    from db.session import SessionLocal

    month_path = month_dir(year, month)
    out: dict[str, Any] = {
        "year": int(year) if str(year).isdigit() else year,
        "month": month,
        "month_dir": month_path,
        "solicitud_path": os.path.join(month_path, "Solicitud.xlsx"),
        "solicitud_exists": os.path.isfile(os.path.join(month_path, "Solicitud.xlsx")),
        "sheets": [],
        "solicitud_sheet": None,
        "total_rows": 0,
        "recepcion": {"recibido": 0, "recibido_con_error": 0, "no_recibido": 0, "pendiente": 0, "otro": 0},
        "correo_solicitud": {"enviado": 0, "omitido": 0, "error": 0, "pendiente": 0, "otro": 0},
        "correo_recepcion": {"confirmacion": 0, "observacion": 0, "recordatorio": 0, "pendiente": 0},
        "recordatorios": {"con_recordatorio": 0, "total_envios": 0},
        "xml_extract": {"ok": 0, "observacion": 0, "pendiente": 0, "con_archivo": 0},
        "archivos_mes": {"xml": 0, "pdf": 0},
        "pagos": {
            "sheet_exists": False,
            "total_rows": 0,
            "enviado": 0,
            "pendiente": 0,
            "error": 0,
            "omitido": 0,
            "otro": 0,
        },
        "rows": [],
        "rows_truncated": False,
        "read_error": None,
        "mtime": None,
    }
    if os.path.isdir(month_path):
        out["archivos_mes"]["xml"] = len([f for f in os.listdir(month_path) if f.lower().endswith(".xml")])
        out["archivos_mes"]["pdf"] = len([f for f in os.listdir(month_path) if f.lower().endswith(".pdf")])

    try:
        with SessionLocal() as session:
            periodo = session.execute(
                select(Periodo).where(
                    Periodo.anio == int(year),
                    Periodo.mes_nombre == (normalizar_mes(month) or month),
                )
            ).scalar_one_or_none()
            if periodo is None:
                return None
            rows = session.execute(
                select(Boleta, BoletaXmlData, Docente, Institucion)
                .outerjoin(BoletaXmlData, BoletaXmlData.boleta_id == Boleta.id)
                .outerjoin(Docente, Docente.id == Boleta.docente_id)
                .outerjoin(Institucion, Institucion.id == Boleta.institucion_id)
                .where(Boleta.periodo_id == periodo.id)
                .order_by(Boleta.id.asc())
            ).all()
    except SQLAlchemyError:
        _LOG.exception("Error de base de datos en _excel_avance_from_db")
        return None

    out["total_rows"] = len(rows)
    limit = min(int(row_limit), len(rows)) if row_limit > 0 else len(rows)
    out["rows_truncated"] = len(rows) > limit
    for idx, (bo, xml, docente, institucion) in enumerate(rows[:limit]):
        estado_excel = str(getattr(bo, "estado_recepcion", "") or "").strip()
        if estado_excel.lower() in {"nan", "none", "nat"}:
            estado_excel = ""
        recep = str(getattr(bo, "recepcion_status", "") or "").upper()
        # Sin marca en el Excel, la recepción todavía no empezó. Un estado
        # proyectado como error o no recibido no debe adelantarse al paso 3.
        if not estado_excel:
            out["recepcion"]["pendiente"] += 1
            estado_ef = ""
        elif recep == "RECIBIDO_OK":
            out["recepcion"]["recibido"] += 1
            estado_ef = "RECIBIDO"
        elif recep == "RECIBIDO_ERROR":
            out["recepcion"]["recibido_con_error"] += 1
            estado_ef = "RECIBIDO CON ERROR"
        elif recep == "NO_RECIBIDO":
            out["recepcion"]["no_recibido"] += 1
            estado_ef = "NO RECIBIDO"
        else:
            out["recepcion"]["pendiente"] += 1
            estado_ef = ""

        xml_status = str(getattr(bo, "xml_status", "") or "").upper()
        if xml_status == "OK":
            out["xml_extract"]["ok"] += 1
            out["xml_extract"]["con_archivo"] += 1
            xml_clase = "ok"
            obs_xml = "Datos extraídos OK"
        elif xml_status == "ERROR":
            out["xml_extract"]["observacion"] += 1
            out["xml_extract"]["con_archivo"] += 1
            xml_clase = "observacion"
            obs_xml = str(getattr(xml, "observaciones_xml", "") or "")
        else:
            out["xml_extract"]["pendiente"] += 1
            xml_clase = "pendiente"
            obs_xml = ""

        has_xml_evidence = bool(
            xml
            and (
                _cell_str(getattr(xml, "numero_boleta", None))
                or _cell_str(getattr(xml, "descripcion_linea", None))
                or _cell_str(getattr(xml, "total_honorarios", None))
                or _cell_str(getattr(bo, "descripcion", None))
            )
        )

        sr = getattr(bo, "solicitud_row", None) if isinstance(getattr(bo, "solicitud_row", None), dict) else {}
        correo_raw = _solicitud_field(sr, "Correo Enviado")
        correo_clase = classify_mail_flag(correo_raw)
        if correo_clase not in out["correo_solicitud"]:
            correo_clase = "otro"
        out["correo_solicitud"][correo_clase] += 1
        correo_rx = correo_raw

        mail_rx = str(getattr(bo, "mail_recepcion_status", "") or "").upper()
        correo_recepcion = ""
        if mail_rx == "ENVIADO_OK":
            correo_recepcion = "Enviado (confirmación)"
        elif mail_rx == "ENVIADO_PROBLEMA":
            correo_recepcion = "Enviado (observación/reenvío)"
        name = _solicitud_field(sr, "NAME") or str(getattr(docente, "nombre_completo", "") or "")
        sede = _solicitud_field(sr, "SEDE") or str(getattr(docente, "sede", "") or "")
        email = _solicitud_field(sr, "Email_Docente", "Correo_Personal") or str(
            getattr(docente, "email_personal", "") or ""
        )
        email_dp = _solicitud_field(sr, "Email_DP") or str(getattr(docente, "email_dp", "") or "")
        location = _solicitud_field(sr, "LOCATION")
        nombre_razon = _solicitud_field(sr, "NOMBRE RAZON") or str(getattr(institucion, "nombre_razon", "") or "")
        direccion_razon = _solicitud_field(sr, "DireccionRazon") or str(
            getattr(institucion, "direccion_razon", "") or ""
        )

        row_payload = {
            "row": idx + 2,
            "emplid": fmt.format_rut_cl(getattr(bo, "emplid", "")) or str(getattr(bo, "emplid", "") or ""),
            "rut_sin_dv": fmt.format_rut_sin_dv(getattr(bo, "emplid", "")) or "",
            "name": name,
            "sede": sede,
            "location": location,
            "email": email,
            "email_dp": email_dp,
            "rut_razon": fmt.format_rut_cl(getattr(bo, "rut_razon", "")) or str(getattr(bo, "rut_razon", "") or ""),
            "nombre_razon": nombre_razon,
            "direccion_razon": direccion_razon,
            "glosa": str(getattr(bo, "glosa", "") or ""),
            "provisionado": _es_glosa_provisionado(getattr(bo, "glosa", "")),
            "estado_recepcion": str(getattr(bo, "estado_recepcion", "") or ""),
            "estado_recepcion_efectivo": estado_ef,
            "glosa_xml_coincide": (
                (str(getattr(bo, "glosa_match_mode", "") or "") != "distinta") if has_xml_evidence else None
            ),
            "glosa_match_mode": (
                str(getattr(bo, "glosa_match_mode", "") or "") if has_xml_evidence else ""
            ),
            "correo_enviado": correo_rx,
            "correo_clase": correo_clase,
            "recordatorios": _solicitud_field(sr, "Recordatorios Enviados"),
            "observaciones": str(getattr(bo, "observaciones_recepcion", "") or ""),
            "observacion_descartes": _solicitud_field(sr, "Observacion_Descartes"),
            "archivo_xml": _solicitud_field(sr, "archivo_xml") or str(getattr(bo, "descripcion", "") or ""),
            "archivo_xml_usado": str(getattr(bo, "descripcion", "") or ""),
            "observaciones_xml": obs_xml,
            "xml_clase": xml_clase,
            "numero_boleta_xml": fmt.format_folio(getattr(xml, "numero_boleta", None)) if xml else "",
            "fecha_boleta_xml": str(getattr(xml, "fecha_boleta", "") or "") if xml else "",
            "rut_emisor_xml": fmt.format_rut_cl(getattr(xml, "rut_emisor", "") if xml else "") or "",
            "rut_receptor_xml": fmt.format_rut_cl(getattr(xml, "rut_receptor", "") if xml else "") or "",
            "nombre_receptor_xml": "",
            "total_honorarios_xml": fmt.format_monto_cl(getattr(xml, "total_honorarios", None)) if xml else "",
            "liquido_honorarios_xml": fmt.format_monto_cl(getattr(xml, "liquido_honorarios", None)) if xml else "",
            "impuesto_honorarios_xml": fmt.format_monto_cl(getattr(xml, "impuesto_honorarios", None)) if xml else "",
            "descripcion_xml": str(getattr(xml, "descripcion_linea", "") or "") if xml else "",
            "correo_recepcion_enviado": correo_recepcion,
            "monto": fmt.format_monto_cl(getattr(bo, "monto_bruto", None)) or "",
        }
        rec_text = str(row_payload["recordatorios"] or "").strip()
        rec_n = 0
        if rec_text:
            try:
                rec_n = int(float(rec_text.replace(",", ".")))
            except ValueError:
                digits = "".join(ch for ch in rec_text if ch.isdigit())
                rec_n = int(digits) if digits else 0
        if rec_n <= 0 and fila_recordatorio_recepcion(
            estado_ef,
            row_payload.get("observacion_descartes"),
            correo_recepcion,
        ):
            rec_n = 1
            row_payload["recordatorios"] = "1"
        if rec_n > 0:
            out["recordatorios"]["con_recordatorio"] += 1
            out["recordatorios"]["total_envios"] += rec_n
        elif classify_mail_flag(correo_raw) == "enviado" and "recordatorio" in correo_raw.lower():
            out["recordatorios"]["con_recordatorio"] += 1

        out["rows"].append(row_payload)

    # KPIs de pagos desde snapshot JSONB del período
    try:
        import period_snapshots

        pagos_snap = period_snapshots.load_pagos_snapshot(year, month)
        if pagos_snap and pagos_snap.get("exists"):
            prow = pagos_snap.get("rows") or []
            out["pagos"]["sheet_exists"] = True
            out["pagos"]["total_rows"] = len(prow)
            for r in prow:
                correo = str(r.get("Correo Enviado") or "").strip().lower()
                if not correo:
                    out["pagos"]["pendiente"] += 1
                elif "error" in correo:
                    out["pagos"]["error"] += 1
                elif "omit" in correo:
                    out["pagos"]["omitido"] += 1
                elif "enviad" in correo:
                    out["pagos"]["enviado"] += 1
                else:
                    out["pagos"]["otro"] += 1
    except Exception:
        pass

    # Completar estado_pago en filas de avance (ya proyectado en boletas)
    try:
        for idx, (bo, *_rest) in enumerate(rows[:limit]):
            if idx < len(out["rows"]):
                ep = str(getattr(bo, "estado_pago", "") or "")
                if ep:
                    out["rows"][idx]["estado_pago"] = ep
                    out["rows"][idx]["observaciones_pago"] = str(
                        getattr(bo, "observaciones_pago", "") or ""
                    )
    except Exception:
        pass

    out["solicitud_exists"] = len(rows) > 0
    out["source"] = "postgresql"
    return out


def _contar_correo_recepcion(df) -> dict[str, int]:
    counts = {"confirmacion": 0, "observacion": 0, "recordatorio": 0, "pendiente": 0}
    if df is None or "Estado_Recepcion" not in df.columns:
        return counts
    for _, row in df.iterrows():
        estado = _cell_str(row.get("Estado_Recepcion")).upper()
        marca = _cell_str(row.get("Correo_Recepcion_Enviado")).lower()
        enviado = "enviado" in marca
        if estado == "RECIBIDO":
            if enviado and "confirm" in marca:
                counts["confirmacion"] += 1
            elif not enviado:
                counts["pendiente"] += 1
        elif estado == "RECIBIDO CON ERROR":
            if enviado:
                counts["observacion"] += 1
            else:
                counts["pendiente"] += 1
        elif estado == "NO RECIBIDO" and enviado:
            if _cell_str(row.get("Observacion_Descartes")):
                counts["observacion"] += 1
            else:
                counts["recordatorio"] += 1
    return counts


def _solicitud_field(solicitud_row: dict[str, Any] | None, *names: str) -> str:
    """Lee un dato de la fila Solicitud guardada en BD (NAME, email, sede, etc.)."""
    if not isinstance(solicitud_row, dict):
        return ""
    for name in names:
        text = _cell_str(solicitud_row.get(name))
        if text:
            return text
    return ""


def _classify_xml_obs(value: Any) -> str:
    text = _cell_str(value)
    if not text:
        return "pendiente"
    low = text.upper()
    if "DATOS EXTRAIDOS OK" in low or low.endswith(" OK") or "EXTRAIDOS OK" in low:
        return "ok"
    return "observacion"


def _read_solicitud_workbook(path: str):
    """Lee hojas útiles de Solicitud.xlsx; si Excel lo tiene abierto, copia a temp."""
    import shutil
    import tempfile

    import pandas as pd
    from openpyxl import load_workbook
    from schema_validator import find_sheet

    def _load(src: str):
        wb = load_workbook(src, read_only=True, data_only=True)
        try:
            sheet_names = list(wb.sheetnames)
        finally:
            wb.close()
        solicitud_sheet = find_sheet(sheet_names, "Solicitud") or sheet_names[0]
        df = pd.read_excel(src, sheet_name=solicitud_sheet, engine="openpyxl")
        pagos_sheet = find_sheet(sheet_names, "Pagos")
        df_pagos = None
        if pagos_sheet:
            df_pagos = pd.read_excel(src, sheet_name=pagos_sheet, engine="openpyxl")
        return df, sheet_names, solicitud_sheet, pagos_sheet, df_pagos

    try:
        return _load(path)
    except PermissionError:
        fd, tmp = tempfile.mkstemp(suffix=".xlsx")
        os.close(fd)
        try:
            shutil.copy2(path, tmp)
            return _load(tmp)
        finally:
            try:
                os.remove(tmp)
            except OSError:
                pass


def excel_avance(year: int | str, month: str, *, row_limit: int = 500) -> dict[str, Any]:
    """Avance del período; cada fila trae ``discard_code`` con el motivo de la boleta no tomada."""
    from stages.docente_mensajes import codigo_descarte

    out = _excel_avance(year, month, row_limit=row_limit)
    for row in out.get("rows") or []:
        row["discard_code"] = codigo_descarte(row.get("observacion_descartes"))
    return out


def _excel_avance(year: int | str, month: str, *, row_limit: int = 500) -> dict[str, Any]:
    """Avance vivo leído de Solicitud.xlsx (sin abrir el archivo en Excel).

    Si el Excel del mes está en disco, esa es la fuente: los pasos 1, 3 y 4
    escriben ahí. La base solo entra cuando no hay archivo local.
    """
    month_path = month_dir(year, month)
    solicitud_local = os.path.join(month_path, "Solicitud.xlsx")
    if read_precedence.bd_manda() and not os.path.isfile(solicitud_local):
        from_db = _excel_avance_from_db(year, month, row_limit=row_limit)
        if from_db is not None:
            return from_db
        # Modo fuente de verdad BD: evita fallback silencioso a Excel.
        month_path = month_dir(year, month)
        return {
            "year": int(year) if str(year).isdigit() else year,
            "month": month,
            "month_dir": month_path,
            "solicitud_path": os.path.join(month_path, "Solicitud.xlsx"),
            "solicitud_exists": os.path.isfile(os.path.join(month_path, "Solicitud.xlsx")),
            "sheets": [],
            "solicitud_sheet": None,
            "total_rows": 0,
            "recepcion": {
                "recibido": 0,
                "recibido_con_error": 0,
                "no_recibido": 0,
                "pendiente": 0,
                "otro": 0,
            },
            "correo_solicitud": {"enviado": 0, "omitido": 0, "error": 0, "pendiente": 0, "otro": 0},
            "correo_recepcion": {"confirmacion": 0, "observacion": 0, "recordatorio": 0, "pendiente": 0},
            "recordatorios": {"con_recordatorio": 0, "total_envios": 0},
            "xml_extract": {"ok": 0, "observacion": 0, "pendiente": 0, "con_archivo": 0},
            "archivos_mes": {"xml": 0, "pdf": 0},
            "pagos": {
                "sheet_exists": False,
                "total_rows": 0,
                "enviado": 0,
                "pendiente": 0,
                "error": 0,
                "omitido": 0,
                "otro": 0,
            },
            "rows": [],
            "rows_truncated": False,
            "read_error": "BH_READ_FROM_DB=1 y no se pudo leer estado canónico desde PostgreSQL.",
            "mtime": None,
        }
    month_path = month_dir(year, month)
    out: dict[str, Any] = {
        "year": int(year) if str(year).isdigit() else year,
        "month": month,
        "month_dir": month_path,
        "solicitud_path": os.path.join(month_path, "Solicitud.xlsx"),
        "solicitud_exists": False,
        "sheets": [],
        "solicitud_sheet": None,
        "total_rows": 0,
        "recepcion": {
            "recibido": 0,
            "recibido_con_error": 0,
            "no_recibido": 0,
            "pendiente": 0,
            "otro": 0,
        },
        "correo_solicitud": {"enviado": 0, "omitido": 0, "error": 0, "pendiente": 0, "otro": 0},
        "correo_recepcion": {"confirmacion": 0, "observacion": 0, "recordatorio": 0, "pendiente": 0},
        "recordatorios": {"con_recordatorio": 0, "total_envios": 0},
        "xml_extract": {"ok": 0, "observacion": 0, "pendiente": 0, "con_archivo": 0},
        "archivos_mes": {"xml": 0, "pdf": 0},
        "pagos": {
            "sheet_exists": False,
            "total_rows": 0,
            "enviado": 0,
            "pendiente": 0,
            "error": 0,
            "omitido": 0,
            "otro": 0,
        },
        "rows": [],
        "rows_truncated": False,
        "read_error": None,
        "mtime": None,
    }

    if not os.path.isdir(month_path):
        return out

    out["archivos_mes"]["xml"] = len(
        [f for f in os.listdir(month_path) if f.lower().endswith(".xml")]
    )
    out["archivos_mes"]["pdf"] = len(
        [f for f in os.listdir(month_path) if f.lower().endswith(".pdf")]
    )

    solicitud = out["solicitud_path"]
    if not os.path.isfile(solicitud):
        return out

    out["solicitud_exists"] = True
    try:
        out["mtime"] = datetime.fromtimestamp(os.path.getmtime(solicitud)).isoformat(timespec="seconds")
    except OSError:
        pass

    try:
        df, sheet_names, sheet, pagos_sheet, df_pagos = _read_solicitud_workbook(solicitud)
        df = aplicar_recepcion_viva(df, month_path)
        out["sheets"] = sheet_names
        out["solicitud_sheet"] = sheet
        out["total_rows"] = int(len(df))

        if "Estado_Recepcion" in df.columns:
            for _, row in df.iterrows():
                _estado_rx, estado_ef, _glosa_ok, _glosa_xml, _glosa_mode = recepcion_efectivo_fila(
                    row, df.columns, month_path
                )
                _inc_recepcion_kpi(out["recepcion"], estado_ef)

        if "Correo Enviado" in df.columns:
            for raw in df["Correo Enviado"]:
                out["correo_solicitud"][classify_mail_flag(raw)] += 1

        out["correo_recepcion"] = _contar_correo_recepcion(df)
        for _, row in df.iterrows():
            text = _cell_str(row.get("Recordatorios Enviados")) if "Recordatorios Enviados" in df.columns else ""
            n = 0
            if text:
                try:
                    n = int(float(text.replace(",", ".")))
                except ValueError:
                    digits = "".join(ch for ch in text if ch.isdigit())
                    n = int(digits) if digits else 0
            if n <= 0 and fila_recordatorio_recepcion(
                row.get("Estado_Recepcion"),
                row.get("Observacion_Descartes"),
                row.get("Correo_Recepcion_Enviado"),
            ):
                n = 1
            if n > 0:
                out["recordatorios"]["con_recordatorio"] += 1
                out["recordatorios"]["total_envios"] += n

        if "Observaciones_XML" in df.columns:
            for raw in df["Observaciones_XML"]:
                out["xml_extract"][_classify_xml_obs(raw)] += 1
        else:
            out["xml_extract"]["pendiente"] = out["total_rows"]

        if "archivo_xml" in df.columns:
            out["xml_extract"]["con_archivo"] = int(
                sum(1 for raw in df["archivo_xml"] if _cell_str(raw))
            )

        if pagos_sheet and df_pagos is not None:
            out["pagos"]["sheet_exists"] = True
            out["pagos"]["total_rows"] = int(len(df_pagos))
            if "Correo Enviado" in df_pagos.columns:
                for raw in df_pagos["Correo Enviado"]:
                    out["pagos"][classify_mail_flag(raw)] += 1
            else:
                out["pagos"]["pendiente"] = out["pagos"]["total_rows"]

        if row_limit > 0:
            limit = min(int(row_limit), len(df))
            out["rows_truncated"] = len(df) > limit
            rows: list[dict[str, Any]] = []
            from db.payment_repository import estados_pago_por_fila

            pagos_por_fila = estados_pago_por_fila(df, df_pagos)

            for idx in range(limit):
                row = df.iloc[idx]
                correo_raw = row.get("Correo Enviado") if "Correo Enviado" in df.columns else ""
                obs_xml_raw = (
                    row.get("Observaciones_XML") if "Observaciones_XML" in df.columns else ""
                )
                estado_rx, estado_rx_efectivo, glosa_xml_coincide, glosa_xml, glosa_match_mode = recepcion_efectivo_fila(
                    row, df.columns, month_path
                )
                glosa_pedida = excel_row_str(row, df.columns, "GLOSA")
                rows.append(
                    {
                        "row": int(idx) + 2,
                        "emplid": fmt.format_rut_cl(row.get("EMPLID")) or excel_row_str(row, df.columns, "EMPLID"),
                        "rut_sin_dv": fmt.format_rut_sin_dv(row.get("RUT_SIN_DV")) or excel_row_str(row, df.columns, "RUT_SIN_DV"),
                        "name": excel_row_str(row, df.columns, "NAME"),
                        "sede": excel_row_str(row, df.columns, "SEDE"),
                        "location": excel_row_str(row, df.columns, "LOCATION"),
                        "email": excel_row_str(row, df.columns, "Email_Docente"),
                        "email_dp": excel_row_str(row, df.columns, "Email_DP"),
                        "rut_razon": fmt.format_rut_cl(row.get("RUT RAZON")) or excel_row_str(row, df.columns, "RUT RAZON"),
                        "nombre_razon": excel_row_str(row, df.columns, "NOMBRE RAZON"),
                        "direccion_razon": excel_row_str(row, df.columns, "DireccionRazon"),
                        "glosa": glosa_pedida,
                        "provisionado": _es_glosa_provisionado(glosa_pedida),
                        "estado_recepcion": estado_rx,
                        "estado_recepcion_efectivo": estado_rx_efectivo,
                        "glosa_xml_coincide": glosa_xml_coincide,
                        "glosa_match_mode": glosa_match_mode,
                        "correo_enviado": excel_row_str(row, df.columns, "Correo Enviado"),
                        "correo_clase": classify_mail_flag(correo_raw),
                        "recordatorios": (
                            excel_row_str(row, df.columns, "Recordatorios Enviados")
                            if excel_row_str(row, df.columns, "Recordatorios Enviados")
                            not in {"", "0", "0.0"}
                            else (
                                "1"
                                if fila_recordatorio_recepcion(
                                    row.get("Estado_Recepcion"),
                                    row.get("Observacion_Descartes"),
                                    row.get("Correo_Recepcion_Enviado"),
                                )
                                else excel_row_str(row, df.columns, "Recordatorios Enviados")
                            )
                        ),
                        "observaciones": excel_row_str(row, df.columns, "Observaciones"),
                        "observacion_descartes": excel_row_str(row, df.columns, "Observacion_Descartes"),
                        "archivo_xml": excel_row_str(row, df.columns, "archivo_xml"),
                        "archivo_xml_usado": excel_row_str(row, df.columns, "Archivo_XML_Usado"),
                        "observaciones_xml": excel_row_str(row, df.columns, "Observaciones_XML"),
                        "xml_clase": _classify_xml_obs(obs_xml_raw),
                        "numero_boleta_xml": fmt.format_folio(row.get("numeroBoleta_XML")) or excel_row_str(row, df.columns, "numeroBoleta_XML"),
                        "fecha_boleta_xml": excel_row_str(row, df.columns, "fechaBoleta_XML"),
                        "rut_emisor_xml": fmt.format_rut_cl(row.get("rutEmisorCompleto_XML")) or excel_row_str(row, df.columns, "rutEmisorCompleto_XML"),
                        "rut_receptor_xml": fmt.format_rut_cl(row.get("rutReceptorCompleto_XML")) or excel_row_str(row, df.columns, "rutReceptorCompleto_XML"),
                        "nombre_receptor_xml": excel_row_str(row, df.columns, "nombreReceptor_XML"),
                        "total_honorarios_xml": fmt.format_monto_cl(row.get("totalHonorarios_XML")) or excel_row_str(row, df.columns, "totalHonorarios_XML"),
                        "liquido_honorarios_xml": fmt.format_monto_cl(row.get("liquidoHonorarios_XML")) or excel_row_str(row, df.columns, "liquidoHonorarios_XML"),
                        "impuesto_honorarios_xml": fmt.format_monto_cl(row.get("impuestoHonorarios_XML")) or excel_row_str(row, df.columns, "impuestoHonorarios_XML"),
                        "descripcion_xml": glosa_xml,
                        "correo_recepcion_enviado": excel_row_str(row, df.columns, "Correo_Recepcion_Enviado"),
                        "monto": fmt.format_monto_cl(row.get("CUS_TOT_HON")) or excel_row_str(row, df.columns, "CUS_TOT_HON"),
                    }
                )
                pago = pagos_por_fila.get(df.index[idx])
                if pago:
                    rows[-1]["estado_pago"], rows[-1]["observaciones_pago"] = pago
            out["rows"] = rows
    except Exception as e:
        out["read_error"] = str(e)

    return out
