"""Contexto operativo para la UI de Operación (prerequisitos, KPIs, artefactos)."""
from __future__ import annotations

import glob
import os
from datetime import datetime
from typing import Any

import config
import display_format as fmt
import ops_execution_history
import stage_commands
import inbox_gaps
from settings import get_bool_setting

_RECEPCION_VIVA_CACHE: dict[tuple, Any] = {}

def _month_dir(year: int | str, month: str) -> str:
    return os.path.join(config.RAIZ, str(year), month)


def _es_glosa_provisionado(glosa: object) -> bool:
    text = str(glosa or "").lower()
    return any(token in text for token in ("provisionado", "provisonado", "provs"))


def _excel_row_str(row_obj: Any, df_columns: Any, *names: str) -> str:
    for name in names:
        if name in df_columns:
            return _cell_str(row_obj.get(name))
    return ""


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


def _recepcion_efectivo_fila(
    row_obj: Any, df_columns: Any, month_path: str
) -> tuple[str, str, bool, str, str]:
    """(estado Excel, estado efectivo, glosa coincide, glosa XML usada, modo coincidencia)."""
    from stages.stage3.revision_core import clasificar_coincidencia_glosa

    glosa_pedida = _excel_row_str(row_obj, df_columns, "GLOSA")
    glosa_xml = _glosa_xml_viva(row_obj, month_path)
    glosa_match_mode = "exacta" if not glosa_xml else clasificar_coincidencia_glosa(glosa_pedida, glosa_xml)
    glosa_xml_coincide = glosa_match_mode != "distinta"
    estado_rx = _excel_row_str(row_obj, df_columns, "Estado_Recepcion")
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


def _aplicar_recepcion_viva(df, month_path: str):
    """Mientras el paso 3 no dejó marca, Avance refleja las boletas que ya están en la carpeta."""
    import logging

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
    cached = _RECEPCION_VIVA_CACHE.get(firma)
    if cached is not None:
        return cached.copy()

    previo = logging.root.manager.disable
    logging.disable(logging.CRITICAL)
    try:
        preview, _stats = core.procesar_filas(trabajo, month_path, _AvancePreviewUI())
    except Exception:
        logging.disable(previo)
        return trabajo
    finally:
        logging.disable(previo)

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
    _RECEPCION_VIVA_CACHE.clear()
    _RECEPCION_VIVA_CACHE[firma] = trabajo.copy()
    return trabajo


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
    from db.session import SessionLocal

    month_path = _month_dir(year, month)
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
                select(Periodo).where(Periodo.anio == int(year), Periodo.mes_nombre == month)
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
        correo_clase = _classify_mail_flag(correo_raw)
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
        if rec_n <= 0 and _fila_recordatorio_recepcion(
            estado_ef,
            row_payload.get("observacion_descartes"),
            correo_recepcion,
        ):
            rec_n = 1
            row_payload["recordatorios"] = "1"
        if rec_n > 0:
            out["recordatorios"]["con_recordatorio"] += 1
            out["recordatorios"]["total_envios"] += rec_n
        elif _classify_mail_flag(correo_raw) == "enviado" and "recordatorio" in correo_raw.lower():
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


def _check_item(item_id: str, label: str, ok: bool, message: str = "", *, blocking: bool = True) -> dict[str, Any]:
    return {
        "id": item_id,
        "label": label,
        "ok": ok,
        "blocking": blocking,
        "message": message,
    }


def prerequisite_checklist(stage_num: int, year: int | str, month: str) -> list[dict[str, Any]]:
    """Checklist detallado para la UI (bloqueo si algún ítem blocking falla)."""
    items: list[dict[str, Any]] = []
    month_path = _month_dir(year, month)
    month_exists = os.path.isdir(month_path)

    items.append(
        _check_item(
            "period_folder",
            "Carpeta del período existe",
            month_exists,
            "" if month_exists else f"No existe: {month_path}",
        )
    )

    if stage_num == 0:
        if month_exists:
            maestros = [
                f
                for f in os.listdir(month_path)
                if f.lower().endswith(".xlsx") and os.path.isfile(os.path.join(month_path, f))
            ]
            items.append(
                _check_item(
                    "maestro",
                    "Hay al menos un Excel maestro en la carpeta del mes",
                    len(maestros) > 0,
                    "Sube el archivo maestro (.xlsx) a la carpeta del mes.",
                )
            )
        root_xlsx = [
            f
            for f in os.listdir(config.RAIZ)
            if f.lower().endswith(".xlsx") and os.path.isfile(os.path.join(config.RAIZ, f))
        ]
        bd_ok = any("bd" in f.lower() or "docentes" in f.lower() for f in root_xlsx)
        items.append(
            _check_item(
                "bd_docentes",
                "BD-DOCENTES (o similar) en la raíz del proyecto",
                bd_ok,
                "Coloca BD-DOCENTES.xlsx en la raíz del repositorio.",
            )
        )
        return items

    if stage_num == 1:
        items.append(
            _check_item(
                "adjunto_ejemplo",
                "PDF de ejemplo para correos (EjemploEnvioBoleta.pdf)",
                os.path.isfile(config.ARCHIVO_ADJUNTO),
                f"No encontrado: {config.ARCHIVO_ADJUNTO}",
            )
        )

    solicitud = os.path.join(month_path, "Solicitud.xlsx")
    if stage_num in (1, 3, 4, 5, 6, 7, 8, 9, 10):
        items.append(
            _check_item(
                "solicitud",
                "Solicitud.xlsx en la carpeta del mes",
                os.path.isfile(solicitud),
                f"Ejecuta paso 0 o copia Solicitud.xlsx a {month_path}",
            )
        )

    if stage_num == 2:
        items.append(
            _check_item(
                "outlook_hint",
                "Outlook debe estar disponible en esta máquina",
                True,
                "",
                blocking=False,
            )
        )
        items.append(
            _check_item(
                "fechas_ui",
                "Indica fecha inicio y fin en el formulario",
                True,
                "",
                blocking=False,
            )
        )

    if stage_num == 8:
        map_path = os.path.join(month_path, "map_ip_cft.csv")
        map_ok = os.path.isfile(map_path)
        items.append(
            _check_item(
                "map_csv",
                "CSV de clasificación IP/CFT (map_ip_cft.csv)",
                map_ok,
                ""
                if map_ok
                else "Falta map_ip_cft.csv. Al ejecutar el paso 8 se genera desde Solicitud, o: python herramientas/generar_map_ip_cft.py --year … --month …",
                blocking=False,
            )
        )

    if stage_num in (5, 7):
        items.append(
            _check_item(
                "send_confirm",
                "Envío real requiere confirmación explícita en la UI",
                True,
                "",
                blocking=False,
            )
        )

    return items


def prerequisites_summary(checklist: list[dict[str, Any]]) -> dict[str, Any]:
    blocking = [c for c in checklist if c.get("blocking", True)]
    failed = [c for c in blocking if not c.get("ok")]
    return {
        "ok": len(failed) == 0,
        "message": failed[0]["message"] if failed else "",
        "failed_ids": [c["id"] for c in failed],
    }


def warnings_for_stage(stage_num: int, year: int | str, month: str) -> list[dict[str, str]]:
    warnings: list[dict[str, str]] = []
    month_path = _month_dir(year, month)
    if stage_num in stage_commands.EMAIL_STAGES:
        warnings.append(
            {
                "code": "EMAIL_STAGE",
                "message": "Etapa de correo: sin «Enviar correos reales» solo analiza/previsualiza.",
            }
        )
    if stage_num == 6:
        try:
            info = _avance_pasos_boletas(year, month)
            if int(info.get("faltan") or 0) > 0 and info.get("plazo_abierto"):
                warnings.append(
                    {
                        "code": "RECEPCION_ABIERTA",
                        "message": (
                            f"La recepción sigue abierta y faltan {info['faltan']} boleta(s). "
                            "El informe puede quedar incompleto."
                        ),
                    }
                )
        except Exception:
            pass
    if stage_num == 2:
        warnings.append(
            {
                "code": "OUTLOOK_COM",
                "message": "Requiere Outlook en ejecución en este equipo.",
            }
        )
    if stage_num == 8 and os.path.isdir(month_path):
        map_path = os.path.join(month_path, "map_ip_cft.csv")
        if not os.path.isfile(map_path):
            warnings.append(
                {
                    "code": "STEP8_MAP",
                    "message": "Paso 8: falta map_ip_cft.csv; al ejecutar se genera desde Solicitud (no uses Contabilidad_pagos.csv).",
                }
            )
    xml_count = 0
    if os.path.isdir(month_path):
        xml_count = len([f for f in os.listdir(month_path) if f.lower().endswith(".xml")])
    if stage_num == 3 and xml_count == 0:
        warnings.append(
            {
                "code": "NO_XML",
                "message": "No hay XML en la raíz del mes; ejecuta paso 2 primero.",
            }
        )
    return warnings


def estimated_outputs_for_stage(stage_num: int, year: int | str, month: str) -> list[dict[str, str]]:
    month_path = _month_dir(year, month)
    outputs: list[dict[str, str]] = [
        {"id": "job_log", "label": "Log del job (.log)"},
    ]
    if stage_num == 0:
        outputs.append({"id": "primary", "label": "Solicitud.xlsx generado"})
    elif stage_num == 10:
        outputs.append({"id": "revision_carpetas", "label": "revision_carpetas.xlsx"})
    elif stage_num == 9:
        outputs.append({"id": "resumen_agrupa", "label": "CSV resumen en logs_agrupa/"})
        outputs.append({"id": "primary", "label": "Carpetas IP/CFT por docente"})
    else:
        outputs.append({"id": "primary", "label": "Solicitud.xlsx actualizado"})
    if stage_num in stage_commands.EMAIL_STAGES:
        outputs.append({"id": "outbox", "label": "Entradas en outbox de correo (sqlite)"})
    return outputs


def period_summary(year: int | str, month: str) -> dict[str, Any]:
    """KPIs operativos del período (BD preferente, fallback Excel)."""
    month_path = _month_dir(year, month)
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
        if get_bool_setting("BH_READ_FROM_DB", True):
            return _period_summary_from_db(year, month) or summary
        return summary

    summary["xml_files_in_month"] = len(
        [f for f in os.listdir(month_path) if f.lower().endswith(".xml")]
    )
    summary["pdf_files_in_month"] = len(
        [f for f in os.listdir(month_path) if f.lower().endswith(".pdf")]
    )
    if get_bool_setting("BH_READ_FROM_DB", True):
        from_db = _period_summary_from_db(year, month)
        if from_db is not None:
            # Conserva métricas de archivos en carpeta para contexto operativo.
            from_db["xml_files_in_month"] = summary["xml_files_in_month"]
            from_db["pdf_files_in_month"] = summary["pdf_files_in_month"]
            return _period_summary_con_avance(from_db, year, month)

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
    return _period_summary_con_avance(summary, year, month)


def _period_summary_con_avance(summary: dict[str, Any], year: int | str, month: str) -> dict[str, Any]:
    """Alinea Recibidos del período con lo que Avance ya ve en la carpeta."""
    solicitud = os.path.join(_month_dir(year, month), "Solicitud.xlsx")
    if not os.path.isfile(solicitud):
        return summary
    try:
        avance = excel_avance(year, month, row_limit=0)
    except Exception:
        return summary
    if avance.get("read_error"):
        return summary
    recepcion = avance.get("recepcion") or {}
    summary["total_rows"] = int(avance.get("total_rows") or summary.get("total_rows") or 0)
    summary["recibidos"] = int(recepcion.get("recibido") or 0) + int(recepcion.get("recibido_con_error") or 0)
    summary["no_recibidos"] = int(recepcion.get("no_recibido") or 0)
    summary["solicitud_exists"] = True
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
    month_path = _month_dir(year, month)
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
        base["read_error"] = str(exc)
        return base


def _fila_recordatorio_recepcion(estado: object, descartes: object, correo_recepcion: object) -> bool:
    """Un NO RECIBIDO sin descarte y con aviso del paso 5 ya recibió recordatorio."""
    estado_txt = _cell_str(estado).upper()
    if estado_txt != "NO RECIBIDO":
        return False
    if _cell_str(descartes):
        return False
    marca = _cell_str(correo_recepcion).lower()
    return "enviado" in marca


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


def _cell_str(value: Any) -> str:
    if value is None:
        return ""
    try:
        import pandas as pd

        if pd.isna(value):
            return ""
    except Exception:
        pass
    text = str(value).strip()
    if text.lower() in {"nan", "none", "nat"}:
        return ""
    return text


def _solicitud_field(solicitud_row: dict[str, Any] | None, *names: str) -> str:
    """Lee un dato de la fila Solicitud guardada en BD (NAME, email, sede, etc.)."""
    if not isinstance(solicitud_row, dict):
        return ""
    for name in names:
        text = _cell_str(solicitud_row.get(name))
        if text:
            return text
    return ""


def _classify_mail_flag(value: Any) -> str:
    text = _cell_str(value)
    if not text:
        return "pendiente"
    low = text.lower()
    if "❌" in text or "error" in low or "inválido" in low or "invalido" in low:
        return "error"
    if "omitido" in low:
        return "omitido"
    if "pendiente de confirmar" in low or "rebote" in low:
        return "error" if "rebote" in low else "pendiente"
    if "✅" in text or "enviado" in low:
        return "enviado"
    return "otro"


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
    """Avance vivo leído de Solicitud.xlsx (sin abrir el archivo en Excel).

    Si el Excel del mes está en disco, esa es la fuente: los pasos 1, 3 y 4
    escriben ahí. La base solo entra cuando no hay archivo local.
    """
    month_path = _month_dir(year, month)
    solicitud_local = os.path.join(month_path, "Solicitud.xlsx")
    if get_bool_setting("BH_READ_FROM_DB", True) and not os.path.isfile(solicitud_local):
        from_db = _excel_avance_from_db(year, month, row_limit=row_limit)
        if from_db is not None:
            return from_db
        # Modo fuente de verdad BD: evita fallback silencioso a Excel.
        month_path = _month_dir(year, month)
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
    month_path = _month_dir(year, month)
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
        df = _aplicar_recepcion_viva(df, month_path)
        out["sheets"] = sheet_names
        out["solicitud_sheet"] = sheet
        out["total_rows"] = int(len(df))

        if "Estado_Recepcion" in df.columns:
            for _, row in df.iterrows():
                _estado_rx, estado_ef, _glosa_ok, _glosa_xml, _glosa_mode = _recepcion_efectivo_fila(
                    row, df.columns, month_path
                )
                _inc_recepcion_kpi(out["recepcion"], estado_ef)

        if "Correo Enviado" in df.columns:
            for raw in df["Correo Enviado"]:
                out["correo_solicitud"][_classify_mail_flag(raw)] += 1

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
            if n <= 0 and _fila_recordatorio_recepcion(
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
                    out["pagos"][_classify_mail_flag(raw)] += 1
            else:
                out["pagos"]["pendiente"] = out["pagos"]["total_rows"]

        if row_limit > 0:
            limit = min(int(row_limit), len(df))
            out["rows_truncated"] = len(df) > limit
            rows: list[dict[str, Any]] = []

            for idx in range(limit):
                row = df.iloc[idx]
                correo_raw = row.get("Correo Enviado") if "Correo Enviado" in df.columns else ""
                obs_xml_raw = (
                    row.get("Observaciones_XML") if "Observaciones_XML" in df.columns else ""
                )
                estado_rx, estado_rx_efectivo, glosa_xml_coincide, glosa_xml, glosa_match_mode = _recepcion_efectivo_fila(
                    row, df.columns, month_path
                )
                glosa_pedida = _excel_row_str(row, df.columns, "GLOSA")
                rows.append(
                    {
                        "row": int(idx) + 2,
                        "emplid": fmt.format_rut_cl(row.get("EMPLID")) or _excel_row_str(row, df.columns, "EMPLID"),
                        "rut_sin_dv": fmt.format_rut_sin_dv(row.get("RUT_SIN_DV")) or _excel_row_str(row, df.columns, "RUT_SIN_DV"),
                        "name": _excel_row_str(row, df.columns, "NAME"),
                        "sede": _excel_row_str(row, df.columns, "SEDE"),
                        "location": _excel_row_str(row, df.columns, "LOCATION"),
                        "email": _excel_row_str(row, df.columns, "Email_Docente"),
                        "email_dp": _excel_row_str(row, df.columns, "Email_DP"),
                        "rut_razon": fmt.format_rut_cl(row.get("RUT RAZON")) or _excel_row_str(row, df.columns, "RUT RAZON"),
                        "nombre_razon": _excel_row_str(row, df.columns, "NOMBRE RAZON"),
                        "direccion_razon": _excel_row_str(row, df.columns, "DireccionRazon"),
                        "glosa": glosa_pedida,
                        "provisionado": _es_glosa_provisionado(glosa_pedida),
                        "estado_recepcion": estado_rx,
                        "estado_recepcion_efectivo": estado_rx_efectivo,
                        "glosa_xml_coincide": glosa_xml_coincide,
                        "glosa_match_mode": glosa_match_mode,
                        "correo_enviado": _excel_row_str(row, df.columns, "Correo Enviado"),
                        "correo_clase": _classify_mail_flag(correo_raw),
                        "recordatorios": (
                            _excel_row_str(row, df.columns, "Recordatorios Enviados")
                            if _excel_row_str(row, df.columns, "Recordatorios Enviados")
                            not in {"", "0", "0.0"}
                            else (
                                "1"
                                if _fila_recordatorio_recepcion(
                                    row.get("Estado_Recepcion"),
                                    row.get("Observacion_Descartes"),
                                    row.get("Correo_Recepcion_Enviado"),
                                )
                                else _excel_row_str(row, df.columns, "Recordatorios Enviados")
                            )
                        ),
                        "observaciones": _excel_row_str(row, df.columns, "Observaciones"),
                        "observacion_descartes": _excel_row_str(row, df.columns, "Observacion_Descartes"),
                        "archivo_xml": _excel_row_str(row, df.columns, "archivo_xml"),
                        "archivo_xml_usado": _excel_row_str(row, df.columns, "Archivo_XML_Usado"),
                        "observaciones_xml": _excel_row_str(row, df.columns, "Observaciones_XML"),
                        "xml_clase": _classify_xml_obs(obs_xml_raw),
                        "numero_boleta_xml": fmt.format_folio(row.get("numeroBoleta_XML")) or _excel_row_str(row, df.columns, "numeroBoleta_XML"),
                        "fecha_boleta_xml": _excel_row_str(row, df.columns, "fechaBoleta_XML"),
                        "rut_emisor_xml": fmt.format_rut_cl(row.get("rutEmisorCompleto_XML")) or _excel_row_str(row, df.columns, "rutEmisorCompleto_XML"),
                        "rut_receptor_xml": fmt.format_rut_cl(row.get("rutReceptorCompleto_XML")) or _excel_row_str(row, df.columns, "rutReceptorCompleto_XML"),
                        "nombre_receptor_xml": _excel_row_str(row, df.columns, "nombreReceptor_XML"),
                        "total_honorarios_xml": fmt.format_monto_cl(row.get("totalHonorarios_XML")) or _excel_row_str(row, df.columns, "totalHonorarios_XML"),
                        "liquido_honorarios_xml": fmt.format_monto_cl(row.get("liquidoHonorarios_XML")) or _excel_row_str(row, df.columns, "liquidoHonorarios_XML"),
                        "impuesto_honorarios_xml": fmt.format_monto_cl(row.get("impuestoHonorarios_XML")) or _excel_row_str(row, df.columns, "impuestoHonorarios_XML"),
                        "descripcion_xml": glosa_xml,
                        "correo_recepcion_enviado": _excel_row_str(row, df.columns, "Correo_Recepcion_Enviado"),
                        "monto": fmt.format_monto_cl(row.get("CUS_TOT_HON")) or _excel_row_str(row, df.columns, "CUS_TOT_HON"),
                    }
                )
            out["rows"] = rows
    except Exception as e:
        out["read_error"] = str(e)

    return out


def _last_job_for_stage(jobs: list[dict[str, Any]], stage_num: int) -> dict[str, Any] | None:
    filtered = [j for j in jobs if j.get("stage_num") == stage_num]
    if not filtered:
        return None
    filtered.sort(key=lambda j: j.get("created_at", ""), reverse=True)
    return filtered[0]


def _status_from_last_execution(last: dict[str, Any] | None) -> str | None:
    if not last:
        return None
    st = str(last.get("status", "")).lower()
    if st == "running":
        return "RUNNING"
    if st == "failed":
        return "ERROR"
    if st == "success":
        return "OK"
    # Jobs API antiguos sin status; un log de disco "unknown" no cuenta como paso hecho.
    if st == "unknown" and str(last.get("source") or "") == "api":
        return "OK"
    return None


def _stage1_envio_completo(year: int | str, month: str) -> bool:
    """El paso 1 solo está cerrado si cada fila quedó enviada y confirmada."""
    path = os.path.join(_month_dir(year, month), "Solicitud.xlsx")
    if not os.path.isfile(path):
        return False
    try:
        import pandas as pd

        df = pd.read_excel(path, sheet_name=0, engine="openpyxl")
    except Exception:
        return False
    if "Correo Enviado" not in df.columns or df.empty:
        return False
    for raw in df["Correo Enviado"]:
        clase = _classify_mail_flag(raw)
        if clase != "enviado":
            return False
    return True


def _solicitud_has_resumen_boletas(year: int | str, month: str) -> bool:
    """True si Solicitud.xlsx ya tiene la hoja del informe (paso 6)."""
    path = os.path.join(_month_dir(year, month), "Solicitud.xlsx")
    if not os.path.isfile(path):
        return False
    try:
        from openpyxl import load_workbook

        wb = load_workbook(path, read_only=True, data_only=False)
        names = {str(n).strip().lower() for n in wb.sheetnames}
        wb.close()
        return "resumen boletas" in names
    except Exception:
        return False


def _plazo_recepcion_abierto(year: int | str, month: str) -> bool:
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


def _plazo_recordatorio_cumplido(year: int | str, month: str) -> bool:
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


def _avance_pasos_boletas(year: int | str, month: str) -> dict[str, Any]:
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
        "plazo_abierto": _plazo_recepcion_abierto(year, month),
    }
    month_path = _month_dir(year, month)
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


def _recordatorios_pendientes(year: int | str, month: str) -> int:
    """NO RECIBIDO que todavía no tienen recordatorio ni aviso del paso 5."""
    solicitud = os.path.join(_month_dir(year, month), "Solicitud.xlsx")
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


def _estado_pendiente_boletas(stage_num: int, year: int | str, month: str, base: str) -> tuple[str, str]:
    """OK solo si el paso cerró su trabajo; si faltan boletas, queda Pendiente."""
    if stage_num not in {2, 3, 4, 5} or base == "RUNNING":
        return base, ""
    info = _avance_pasos_boletas(year, month)
    iniciado = {
        2: info["paso2"] or base == "OK",
        3: info["paso3"] or base == "OK",
        4: info["paso4"] or base == "OK",
        5: info["paso5"] or base == "OK",
    }[stage_num]
    if not iniciado:
        return base, ""
    if stage_num == 4 and info["paso3"] and info["extraccion_pendiente"] > 0:
        return "PENDING", f"Faltan {info['extraccion_pendiente']} extracción(es) XML."
    if stage_num == 5 and info["paso3"] and info["correo_recepcion_pendiente"] > 0:
        return "PENDING", f"Faltan {info['correo_recepcion_pendiente']} correo(s) de recepción."
    if info["faltan"] > 0 and info["plazo_abierto"]:
        if stage_num == 5 and info["correo_recepcion_pendiente"] == 0:
            return "PENDING", f"Correos al día. Faltan {info['faltan']} boleta(s)."
        return "PENDING", f"Faltan {info['faltan']} boleta(s). El plazo de recepción sigue abierto."
    if base == "ERROR" and stage_num == 5 and info["paso5"]:
        return "PENDING", "El último envío quedó a medias."
    if base == "ERROR":
        return "ERROR", ""
    return "OK", ""


def ui_status_for_stage(
    stage_num: int,
    year: int | str,
    month: str,
    *,
    jobs: list[dict[str, Any]] | None = None,
    running_job: dict[str, Any] | None = None,
    last_execution: dict[str, Any] | None = None,
) -> str:
    status, _detail = ui_status_detail_for_stage(
        stage_num,
        year,
        month,
        jobs=jobs,
        running_job=running_job,
        last_execution=last_execution,
    )
    return status


def ui_status_detail_for_stage(
    stage_num: int,
    year: int | str,
    month: str,
    *,
    jobs: list[dict[str, Any]] | None = None,
    running_job: dict[str, Any] | None = None,
    last_execution: dict[str, Any] | None = None,
) -> tuple[str, str]:
    if running_job and running_job.get("stage_num") == stage_num:
        return "RUNNING", ""
    last = last_execution
    if not last:
        job = _last_job_for_stage(jobs or [], stage_num)
        if job:
            last = ops_execution_history._api_job_summary(job)
    from_last = _status_from_last_execution(last)
    if stage_num == 1 and from_last == "OK" and not _stage1_envio_completo(year, month):
        return "ERROR", ""
    if from_last:
        return _estado_pendiente_boletas(stage_num, year, month, from_last)
    if stage_num == 0:
        solicitud = os.path.join(_month_dir(year, month), "Solicitud.xlsx")
        if os.path.isfile(solicitud):
            return "OK", ""
    # Paso 6 no escribe log histórico por defecto; la hoja Resumen Boletas es la evidencia.
    if stage_num == 6 and _solicitud_has_resumen_boletas(year, month):
        return "OK", ""
    inferred, detail = _estado_pendiente_boletas(stage_num, year, month, "READY")
    if inferred in {"OK", "PENDING"}:
        return inferred, detail
    checklist = prerequisite_checklist(stage_num, year, month)
    if not prerequisites_summary(checklist)["ok"]:
        return "BLOCKED", ""
    return "READY", ""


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


def period_overview(
    year: int,
    month: str,
    *,
    jobs: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    jobs = jobs or []
    period_jobs = [
        j
        for j in jobs
        if str(j.get("year")) == str(year) and str(j.get("month")) == month
    ]
    running = next((j for j in period_jobs if j.get("status") == "running"), None)
    history_by_stage = ops_execution_history.last_executions_by_stage(
        year, month, api_jobs=jobs
    )

    stages_out: list[dict[str, Any]] = []
    for meta in stage_commands.list_stages_metadata():
        sn = meta["stage_num"]
        checklist = prerequisite_checklist(sn, year, month)
        prereq = prerequisites_summary(checklist)
        last = history_by_stage.get(sn)
        ui_status, status_detail = ui_status_detail_for_stage(
            sn,
            year,
            month,
            jobs=period_jobs,
            running_job=running,
            last_execution=last,
        )
        stages_out.append(
            {
                **meta,
                "ui_status": ui_status,
                "status_detail": status_detail,
                "prerequisites": prereq,
                "checklist": checklist,
                "warnings": warnings_for_stage(sn, year, month),
                "estimated_outputs": estimated_outputs_for_stage(sn, year, month),
                "last_job": last,
            }
        )

    try:
        import email_outbox

        outbox_stats = email_outbox.stats_by_status()
    except Exception:
        outbox_stats = {}

    kpis = period_summary(year, month)
    try:
        avance_pasos = _avance_pasos_boletas(year, month)
        kpis = dict(kpis)
        kpis["faltan_boletas"] = int(avance_pasos.get("faltan") or 0)
        kpis["plazo_recepcion_abierto"] = bool(avance_pasos.get("plazo_abierto"))
        kpis["correo_recepcion_pendiente"] = int(avance_pasos.get("correo_recepcion_pendiente") or 0)
        kpis["plazo_recordatorio_cumplido"] = _plazo_recordatorio_cumplido(year, month)
        kpis["recordatorios_pendientes"] = _recordatorios_pendientes(year, month)
    except Exception:
        pass
    period_status = None
    try:
        import period_policy

        period_status = period_policy.get_period_status(year, month)
    except Exception:
        period_status = None

    try:
        import sync_status

        sync_status_out = sync_status.period_sync_status(year, month)
    except Exception as exc:
        sync_status_out = {"status": "unknown", "message": f"No se pudo evaluar sync_status: {exc}", "details": {}}

    return {
        "period": {"year": year, "month": month, "status": period_status or "abierto"},
        "kpis": kpis,
        "stages": stages_out,
        "running_job": (
            {"id": running["id"], "stage_num": running.get("stage_num"), "type": running.get("type")}
            if running
            else None
        ),
        "outbox_stats": outbox_stats,
        "sync_status": sync_status_out,
        "recommendation": recommend_next_action(
            stages_out,
            kpis=kpis,
            running_job=running,
            outbox_stats=outbox_stats,
            period_status=period_status,
        ),
    }


def recommend_next_action(
    stages: list[dict[str, Any]],
    *,
    kpis: dict[str, Any],
    running_job: dict[str, Any] | None = None,
    outbox_stats: dict[str, int] | None = None,
    period_status: str | None = None,
) -> dict[str, Any]:
    """Sugerencia del siguiente paso operativo (misma lógica que la UI)."""
    outbox_stats = outbox_stats or {}
    try:
        import period_policy

        if period_policy.is_closed_status(period_status):
            return {
                "kind": "review",
                "stage_num": None,
                "title": "Período cerrado",
                "message": (
                    "Este período está cerrado en la base de datos. "
                    "La API no permite jobs ni sesiones interactivas. "
                    "Selecciona un mes abierto o usa la consola con supervisión manual."
                ),
                "action_label": "Cambiar período",
            }
    except Exception:
        pass

    sorted_stages = sorted(stages, key=lambda s: int(s["stage_num"]))

    if running_job:
        sn = int(running_job.get("stage_num", -1))
        return {
            "kind": "wait",
            "stage_num": sn,
            "title": "Job en ejecución",
            "message": f"Espera a que termine el paso {sn} (job {running_job.get('id', '')}).",
            "action_label": "Ver seguimiento",
        }

    pending_outbox = int(outbox_stats.get("pending", 0))
    if pending_outbox > 0:
        return {
            "kind": "outbox",
            "stage_num": None,
            "title": "Correos pendientes en outbox",
            "message": f"Hay {pending_outbox} envío(s) pending. Revisa pestaña Avanzado → Outbox o ejecuta dispatch COM.",
            "action_label": "Ir a Avanzado",
        }

    failed = next(
        (s for s in sorted_stages if s.get("ui_status") == "ERROR" and s.get("enabled_for_api")),
        None,
    )
    if failed:
        sn = int(failed["stage_num"])
        return _recommend_run(
            failed,
            title=f"Reintentar paso {sn}",
            message=f"La última ejecución del paso {sn} falló. Revisa logs y vuelve a ejecutar.",
        )

    if int(kpis.get("total_rows") or 0) == 0:
        step0 = next((s for s in sorted_stages if s.get("stage_num") == 0), None)
        if step0 and step0.get("ui_status") != "OK":
            return _recommend_run(
                step0,
                title="Generar Solicitud",
                message="Aún no hay solicitudes en este período. Empieza por el paso 0.",
            )

    blocked = next((s for s in sorted_stages if s.get("ui_status") == "BLOCKED"), None)
    if blocked:
        sn = int(blocked["stage_num"])
        prereq = blocked.get("prerequisites") or {}
        msg = prereq.get("message") or "Completa los requisitos del checklist."
        return {
            "kind": "fix",
            "stage_num": sn,
            "title": f"Desbloquear paso {sn}",
            "message": msg,
            "action_label": f"Ver paso {sn}",
        }

    def _is_ready_stage(s: dict[str, Any]) -> bool:
        return s.get("ui_status") in {"READY", "PENDING"} and s.get("enabled_for_api")

    ready = next((s for s in sorted_stages if _is_ready_stage(s)), None)
    if ready and int(ready.get("stage_num", -1)) == 0 and int(kpis.get("total_rows") or 0) > 0:
        ready = next(
            (s for s in sorted_stages if _is_ready_stage(s) and int(s["stage_num"]) > 0),
            None,
        )

    no_recibidos = int(kpis.get("no_recibidos") or 0)
    stage3 = next((s for s in sorted_stages if int(s.get("stage_num", -1)) == 3), None)
    stage3_ok = bool(stage3 and stage3.get("ui_status") == "OK")
    trabajo_pendiente = next(
        (
            s
            for s in sorted_stages
            if s.get("ui_status") == "PENDING"
            and s.get("enabled_for_api")
            and "Faltan" in str(s.get("status_detail") or "")
            and "boleta" not in str(s.get("status_detail") or "").lower()
        ),
        None,
    )
    if trabajo_pendiente:
        sn = int(trabajo_pendiente["stage_num"])
        return _recommend_run(
            trabajo_pendiente,
            title=f"Pendiente: paso {sn}",
            message=str(trabajo_pendiente.get("status_detail") or "Este paso todavía tiene trabajo pendiente."),
        )

    def _reminders_recommendation() -> dict[str, Any]:
        return {
            "kind": "reminders",
            "stage_num": 1,
            "title": "Recordatorios a pendientes",
            "message": (
                f"Hay {no_recibidos} fila(s) NO RECIBIDO. "
                "Vuelve al paso 1 en modo solo recordatorios (no reenvía solicitudes originales)."
            ),
            "action_label": "Paso 1 · solo recordatorios",
            "params": {"reminders_only": True},
        }

    # Tras validar (paso 3 OK), si ya no hay trabajo de recepción 2–5 pendiente
    # y aún faltan boletas → priorizar recordatorios antes de pasos ≥6 o “completo”.
    faltan_boletas = int(kpis.get("faltan_boletas") or 0)
    plazo_abierto = bool(kpis.get("plazo_recepcion_abierto"))
    recordatorios_pendientes = int(kpis.get("recordatorios_pendientes") or 0)
    if faltan_boletas > 0 and plazo_abierto and int(kpis.get("correo_recepcion_pendiente") or 0) == 0:
        if bool(kpis.get("plazo_recordatorio_cumplido")) and recordatorios_pendientes > 0:
            return _reminders_recommendation()
        return {
            "kind": "wait",
            "stage_num": 2,
            "title": "Esperar boletas",
            "message": (
                f"Faltan {faltan_boletas} boleta(s) y el plazo de recepción sigue abierto. "
                "Cuando llegue correo nuevo, vuelve a bajar boletas. "
                "El informe espera a que cierre la recepción."
            ),
            "action_label": "Ver paso 2",
        }

    if no_recibidos > 0 and stage3_ok:
        inbound_ready = (
            ready is not None and int(ready.get("stage_num", -1)) in (2, 3, 4, 5)
        )
        if not inbound_ready:
            if plazo_abierto and not bool(kpis.get("plazo_recordatorio_cumplido")):
                pass
            elif recordatorios_pendientes == 0 and "recordatorios_pendientes" in kpis:
                pass
            else:
                return _reminders_recommendation()

    if ready:
        sn = int(ready["stage_num"])
        if sn >= 6 and faltan_boletas > 0 and plazo_abierto:
            return {
                "kind": "wait",
                "stage_num": 2,
                "title": "Esperar boletas",
                "message": (
                    f"Faltan {faltan_boletas} boleta(s). El informe del paso 6 espera "
                    "a que cierre el plazo de recepción."
                ),
                "action_label": "Ver paso 2",
            }
        stage1 = next((s for s in sorted_stages if int(s.get("stage_num", -1)) == 1), None)
        stage1_ok = bool(stage1 and stage1.get("ui_status") == "OK")
        xml_count = int(kpis.get("xml_files_in_month") or 0)
        if sn == 2 and stage1_ok and xml_count == 0:
            return _recommend_run(
                ready,
                title="Cuando lleguen boletas: paso 2",
                message=(
                    "Las solicitudes ya se enviaron. Cuando empiecen a llegar boletas por correo, "
                    "ejecuta el paso 2. Por defecto usa todo el mes; no acotes fechas de más "
                    "(si llega algo fuera del rango, no se baja)."
                ),
            )
        hint = _stage_run_hint(ready, kpis)
        return _recommend_run(
            ready,
            title=f"Paso {sn}",
            message=hint,
        )

    api_stages = [s for s in sorted_stages if s.get("enabled_for_api")]

    def _effectively_complete(s: dict[str, Any]) -> bool:
        if int(s["stage_num"]) == 0 and int(kpis.get("total_rows") or 0) > 0:
            return s.get("ui_status") in ("OK", "READY")
        return s.get("ui_status") == "OK"

    if api_stages and all(_effectively_complete(s) for s in api_stages):
        if no_recibidos > 0 and stage3_ok:
            return _reminders_recommendation()
        return {
            "kind": "complete",
            "stage_num": 10,
            "title": "Pipeline API al día",
            "message": "Todos los pasos 0–10 muestran última ejecución OK. Revisa carpeta/revisión o consola si falta algo manual.",
            "action_label": "Ver paso 10",
        }

    if no_recibidos > 0 and stage3_ok:
        return _reminders_recommendation()

    return {
        "kind": "review",
        "stage_num": 0,
        "title": "Revisar estado",
        "message": "Revisa el listado de pasos en la barra lateral.",
        "action_label": "Ver paso 0",
    }


def _recommend_run(stage: dict[str, Any], *, title: str, message: str) -> dict[str, Any]:
    sn = int(stage["stage_num"])
    extra = ""
    if stage.get("is_email_stage"):
        extra = " En pasos de correo, marca «Enviar correos reales» solo si corresponde."
    return {
        "kind": "run",
        "stage_num": sn,
        "title": title,
        "message": message + extra,
        "action_label": f"Ir a paso {sn}",
    }


def _stage_run_hint(stage: dict[str, Any], kpis: dict[str, Any]) -> str:
    sn = int(stage["stage_num"])
    desc = str(stage.get("description", ""))
    if sn == 2:
        xml = int(kpis.get("xml_files_in_month") or 0)
        if xml == 0:
            return (
                "Bajar boletas desde Outlook. Deja el rango del mes completo salvo que sepas "
                "que debes ampliarlo."
            )
        return f"Extraer boletas del correo ({desc}). Hay {xml} XML en carpeta."
    if sn == 3:
        rec = int(kpis.get("recibidos", 0))
        xml = int(kpis.get("xml_files_in_month", 0))
        return f"Validar recepción ({desc}). Hay {xml} XML y {rec} fila(s) con boleta ya revisada."
    if sn == 4:
        return f"Volcar datos XML al Excel ({desc})."
    if sn in (5, 7):
        return f"{desc}. Sin envío real solo previsualiza/analiza."
    if sn == 8:
        return f"{desc}. Usa map_ip_cft.csv en la carpeta del mes (generar con herramienta)."
    return desc or f"Ejecutar paso {sn}."


def _safe_under_roots(path: str) -> bool:
    path = os.path.abspath(path)
    roots = [os.path.abspath(config.RAIZ), os.path.abspath(os.path.join(config.RAIZ, ".state"))]
    return any(path == r or path.startswith(r + os.sep) for r in roots)


def discover_period_artifacts(stage_num: int, year: int | str, month: str) -> list[dict[str, Any]]:
    """Artefactos conocidos en disco para un período/paso."""
    month_path = _month_dir(year, month)
    found: list[dict[str, Any]] = []

    def add(aid: str, label: str, path: str, kind: str) -> None:
        if path and os.path.isfile(path) and _safe_under_roots(path):
            found.append(
                {
                    "id": aid,
                    "label": label,
                    "path": path,
                    "filename": os.path.basename(path),
                    "kind": kind,
                    "exists": True,
                    "size_bytes": os.path.getsize(path),
                }
            )

    solicitud = os.path.join(month_path, "Solicitud.xlsx")
    add("solicitud", "Solicitud.xlsx", solicitud, "xlsx")
    revision = os.path.join(month_path, "revision_carpetas.xlsx")
    add("revision_carpetas", "revision_carpetas.xlsx", revision, "xlsx")

    agrupa_dir = os.path.join(month_path, "logs_agrupa")
    if os.path.isdir(agrupa_dir):
        csvs = sorted(glob.glob(os.path.join(agrupa_dir, "resumen_agrupa_*.csv")))
        if csvs:
            add("resumen_agrupa", "Resumen agrupación (último CSV)", csvs[-1], "csv")

    return found


def artifacts_for_job(job: dict[str, Any]) -> list[dict[str, Any]]:
    """Artefactos descargables asociados a un job."""
    artifacts: list[dict[str, Any]] = []
    job_id = job.get("id", "")

    def add(aid: str, label: str, path: str, kind: str) -> None:
        if not path or not os.path.isfile(path):
            return
        if not _safe_under_roots(path):
            return
        artifacts.append(
            {
                "id": aid,
                "label": label,
                "path": path,
                "filename": os.path.basename(path),
                "kind": kind,
                "exists": True,
                "size_bytes": os.path.getsize(path),
                "download_url": f"/operations/jobs/{job_id}/artifacts/{aid}",
            }
        )

    log_path = job.get("log_path")
    add("job_log", f"Log del job ({job_id})", log_path, "log")

    stage_num = int(job.get("stage_num", 0))
    year = job.get("year")
    month = job.get("month")
    params = job.get("params") or {}

    primary = job.get("output_path")
    if not primary and year and month:
        primary = stage_commands.primary_output_for_stage(stage_num, year, month, params)
    if primary:
        add("primary", os.path.basename(primary), primary, "xlsx")

    if year and month:
        for art in discover_period_artifacts(stage_num, year, month):
            if art["id"] == "primary" and any(a["id"] == "primary" for a in artifacts):
                continue
            if art["id"] not in {a["id"] for a in artifacts}:
                art = dict(art)
                art["download_url"] = f"/operations/jobs/{job_id}/artifacts/{art['id']}"
                artifacts.append(art)

    return artifacts


def resolve_job_artifact_path(job: dict[str, Any], artifact_id: str) -> str | None:
    for art in artifacts_for_job(job):
        if art["id"] == artifact_id and art.get("exists"):
            return art["path"]
    return None
