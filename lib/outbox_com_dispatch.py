"""Reintento COM leyendo filas `pending` del outbox (sin re-ejecutar el script completo).

Enruta por `stage` hacia los mismos servicios de envío de los pasos 1 / 5 / 7,
reutilizando el `id` de outbox existente.
"""
from __future__ import annotations

import json
import logging
import os

import pandas as pd

import config
import bh_excel_workbook
import email_outbox
import utils
from db.period_label import normalizar_mes
from interaction.auto_adapter import AutoAdapter
from interaction.types import SupervisionMode


def _auto_ui() -> AutoAdapter:
    return AutoAdapter(allow_send=True, auto_accept_confirm=True, auto_accept_mail=True)


def _mes_canonico(mes: str) -> str:
    return normalizar_mes(mes) or str(mes).strip()


def _cerrar_si_sigue_pendiente(ob_id: int, motivo: str) -> str:
    """El servicio puede omitir la fila (ya enviada, cambió de estado); el outbox no debe quedar colgado."""
    st = email_outbox.get_row_status(ob_id)
    if st == "sent":
        return "sent"
    if st == "pending":
        email_outbox.mark_failed(ob_id, motivo)
    return "failed"


def _parse_script1_parts(item_key: str) -> tuple[str, str, str, str, str | None, bool]:
    """Devuelve (año, mes, rut_docente, email, rut_razon|None, provisionado)."""
    parts = item_key.split("|")
    if len(parts) >= 2 and parts[-1].startswith("r") and parts[-1][1:].isdigit():
        parts = parts[:-1]
    provisionado = False
    if parts and parts[-1] == "prov":
        provisionado = True
        parts = parts[:-1]
    # Actual: año|mes|rut|rut_razon|email  (5)
    # Legacy: año|mes|rut|email  (4)
    if len(parts) == 5:
        return str(parts[0]), str(parts[1]), str(parts[2]), str(parts[4]), str(parts[3]), provisionado
    if len(parts) == 4:
        return str(parts[0]), str(parts[1]), str(parts[2]), str(parts[3]), None, provisionado
    raise ValueError(f"item_key script1 inválido ({len(parts)} partes): {item_key!r}")


def _parse_script5_parts(item_key: str) -> tuple[str, str, str, str, str | None]:
    """Devuelve (año, mes, boleta, correo, kind|None).

    Actual: año|mes|boleta|correo|kind, donde boleta puede ser `row:emplid|rut_razon`.
    Legacy: año|mes|boleta|correo.
    """
    parts = item_key.split("|")
    if len(parts) >= 5 and parts[-1] in ("ok", "problema"):
        return parts[0], parts[1], "|".join(parts[2:-2]), parts[-2], parts[-1]
    if len(parts) == 4:
        return parts[0], parts[1], parts[2], parts[3], None
    raise ValueError(f"item_key script5 inválido ({len(parts)} partes): {item_key!r}")


def _script1_tipo_from_stage(stage: str) -> str:
    if stage.endswith(".recordatorio"):
        return "recordatorio"
    return "original"


def _script1_find_idx(
    df: pd.DataFrame,
    año: str,
    mes: str,
    rut: str,
    email: str,
    *,
    rut_razon: str | None = None,
    provisionado: bool = False,
):
    from stages.stage1.mail import es_glosa_provisionado

    mes_u = mes.upper()
    email_l = email.strip().lower()
    rr_norm = utils.normalizar_rut_con_dv(rut_razon) if rut_razon else None
    for idx in df.index:
        try:
            y = str(int(float(df.at[idx, "YEAR"])))
        except (TypeError, ValueError, KeyError):
            y = str(df.at[idx, "YEAR"])
        m = str(df.at[idx, "MONTH"]).strip().upper()
        em = str(df.at[idx, "EMPLID"]).strip()
        eml = str(df.at[idx, "Email_Docente"]).strip().lower()
        if not (y == str(año) and m == mes_u and em == str(rut).strip() and eml == email_l):
            continue
        glosa = df.at[idx, "GLOSA"] if "GLOSA" in df.columns else ""
        if es_glosa_provisionado(glosa) != provisionado:
            continue
        if rr_norm is not None and "RUT RAZON" in df.columns:
            row_rr = utils.normalizar_rut_con_dv(df.at[idx, "RUT RAZON"])
            if row_rr != rr_norm:
                continue
        return idx
    return None


def _dispatch_script1(*, ob_id: int, stage: str, item_key: str, dry_run: bool) -> str:
    from stages.stage1 import mail as mail1
    import period_mail_config

    año, mes_key, rut, email, rut_razon, provisionado = _parse_script1_parts(item_key)
    mes = _mes_canonico(mes_key)
    tipo = _script1_tipo_from_stage(stage)
    ruta_mes = os.path.join(config.RAIZ, año, mes)
    if not os.path.isdir(ruta_mes):
        email_outbox.mark_failed(ob_id, f"Carpeta período inexistente: {ruta_mes}")
        return "failed"
    xlsx = [f for f in os.listdir(ruta_mes) if f.lower().endswith(".xlsx")]
    if not xlsx:
        email_outbox.mark_failed(ob_id, f"Sin Excel en {ruta_mes}")
        return "failed"
    archivo = "Solicitud.xlsx" if "Solicitud.xlsx" in xlsx else xlsx[0]
    ruta_excel = os.path.join(ruta_mes, archivo)
    with pd.ExcelFile(ruta_excel, engine="openpyxl") as xls:
        hoja = utils.pick_excel_sheet(xls.sheet_names)
    df = pd.read_excel(ruta_excel, sheet_name=hoja, engine="openpyxl")
    idx = _script1_find_idx(
        df, año, mes, rut, email, rut_razon=rut_razon, provisionado=provisionado
    )
    if idx is None:
        email_outbox.mark_failed(ob_id, "Fila no encontrada en Excel para item_key")
        return "failed"
    if dry_run:
        logging.info("[dry-run] script1 ob_id=%s idx=%s tipo=%s", ob_id, idx, tipo)
        return "skipped"

    plazos = period_mail_config.get_deadlines(año, mes)
    mail1.enviar_correos(
        _auto_ui(),
        df,
        [idx],
        tipo=tipo,
        force_resend=True,
        allow_send=True,
        supervision_mode=SupervisionMode.BATCH,
        outbox_ids_by_index={idx: ob_id},
        fecha_limite_recepcion=plazos.get("fecha_limite_recepcion"),
        horario_recepcion=plazos.get("horario_recepcion"),
        fecha_limite_recordatorio=plazos.get("fecha_limite_recordatorio"),
        horario_recordatorio=plazos.get("horario_recordatorio"),
        persist_excel=lambda: bh_excel_workbook.replace_sheet_atomically(ruta_excel, hoja, df),
    )
    return _cerrar_si_sigue_pendiente(ob_id, "El paso 1 no envió la fila (correo inválido u omitida)")


def _script5_find_idx(df: pd.DataFrame, item_key: str, año: str, mes: str) -> object | None:
    from stages.stage5 import mail as mail5

    want = item_key.strip().lower()
    _a, _m, boleta, correo, kind = _parse_script5_parts(want)
    for idx, fila in df.iterrows():
        if kind is not None:
            if mail5.item_key_desde_fila(fila, año, mes) == want:
                return idx
            continue
        b = mail5.format_entero(fila.get("numeroBoleta_XML", "N/A")).lower()
        c = str(fila.get("Email_Docente", "")).strip().lower()
        if b == boleta and c == correo:
            return idx
    return None


def _dispatch_script5(*, ob_id: int, item_key: str, dry_run: bool) -> str:
    from stages.context import Stage5Context
    from stages.stage5.service import Stage5Service

    año, mes_key, boleta, _correo, _kind = _parse_script5_parts(item_key)
    mes = _mes_canonico(mes_key)
    ruta_excel = os.path.join(config.RAIZ, año, mes, "Solicitud.xlsx")
    if not os.path.isfile(ruta_excel):
        email_outbox.mark_failed(ob_id, f"No existe {ruta_excel}")
        return "failed"
    df = pd.read_excel(ruta_excel, sheet_name=0, engine="openpyxl")
    idx = _script5_find_idx(df, item_key, año, mes_key)
    if idx is None:
        email_outbox.mark_failed(
            ob_id, "Fila recepción no encontrada o su estado cambió desde el intento original"
        )
        return "failed"
    if dry_run:
        logging.info("[dry-run] script5 ob_id=%s boleta=%s", ob_id, boleta)
        return "skipped"
    try:
        idx_int = int(idx)
    except (TypeError, ValueError):
        idx_int = idx
    ctx = Stage5Context(
        year=año,
        month=mes,
        force_resend=True,
        allow_send=True,
        supervised=True,
        supervision_mode=SupervisionMode.BATCH,
    )
    Stage5Service().run(
        ctx, _auto_ui(), dispatch_outbox={idx_int: ob_id}, dispatch_only_indices={idx_int}
    )
    return _cerrar_si_sigue_pendiente(ob_id, "El paso 5 no envió la fila")


def _dispatch_script7(*, ob_id: int, item_key: str, payload: dict, dry_run: bool) -> str:
    from stages.context import Stage7Context
    from stages.stage7 import mail as mail7
    from stages.stage7.service import Stage7Service

    fecha_pago = str(payload.get("fecha_pago") or "").strip()
    if not fecha_pago:
        email_outbox.mark_failed(ob_id, "payload sin fecha_pago; reenvíe con 7 --fecha-pago o borre la fila")
        return "failed"
    parts = item_key.split("|")
    if len(parts) != 8:
        email_outbox.mark_failed(ob_id, f"item_key script7 inesperado ({len(parts)} partes)")
        return "failed"
    mes_año = parts[0].strip()
    tok = mes_año.rsplit(" ", 1)
    if len(tok) != 2:
        email_outbox.mark_failed(ob_id, f"mes_año_pago inválido: {mes_año!r}")
        return "failed"
    mes, año = _mes_canonico(tok[0]), tok[1]
    ruta_excel = os.path.join(config.RAIZ, año, mes, "Solicitud.xlsx")
    if not os.path.isfile(ruta_excel):
        email_outbox.mark_failed(ob_id, f"No existe {ruta_excel}")
        return "failed"
    df = pd.read_excel(ruta_excel, sheet_name="Pagos", engine="openpyxl")
    want = item_key.strip().lower()
    idx_hit = None
    for idx, fila in df.iterrows():
        if mail7.item_key_desde_fila(fila, f"{mes} {año}") == want:
            idx_hit = idx
            break
    if idx_hit is None:
        email_outbox.mark_failed(ob_id, "Fila Pagos no encontrada para item_key")
        return "failed"
    if dry_run:
        logging.info("[dry-run] script7 ob_id=%s", ob_id)
        return "skipped"
    try:
        idx_int = int(idx_hit)
    except (TypeError, ValueError):
        idx_int = idx_hit
    ctx = Stage7Context(
        year=año,
        month=mes,
        fecha_pago=fecha_pago,
        force_resend=True,
        allow_send=True,
        supervised=True,
        supervision_mode=SupervisionMode.BATCH,
        streamlined=True,
    )
    Stage7Service().run(
        ctx, _auto_ui(), dispatch_outbox={idx_int: ob_id}, dispatch_only_indices={idx_int}
    )
    return _cerrar_si_sigue_pendiente(
        ob_id, "El paso 7 no envió la fila (ya figura como enviada en Pagos)"
    )


def dispatch_pending_com(*, limit: int = 30, dry_run: bool = False) -> tuple[int, int, int]:
    """Procesa filas `pending` FIFO. Retorna (enviados_ok, fallidos, omitidos_dry)."""
    rows = email_outbox.fetch_pending_rows(limit=limit)
    ok = fail = skip = 0
    for row in rows:
        ob_id = int(row["id"])
        stage = str(row["stage"])
        item_key = str(row["item_key"])
        payload: dict = {}
        raw = row.get("payload")
        if raw:
            try:
                payload = json.loads(raw) if isinstance(raw, str) else dict(raw)
            except json.JSONDecodeError:
                payload = {}
        try:
            if stage.startswith("script1.mail_send."):
                r = _dispatch_script1(ob_id=ob_id, stage=stage, item_key=item_key, dry_run=dry_run)
            elif stage == "script5.recepcion_send":
                r = _dispatch_script5(ob_id=ob_id, item_key=item_key, dry_run=dry_run)
            elif stage == "script7.pago_send":
                r = _dispatch_script7(ob_id=ob_id, item_key=item_key, payload=payload, dry_run=dry_run)
            else:
                email_outbox.mark_failed(ob_id, f"stage no soportado para dispatch: {stage}")
                r = "failed"
        except Exception as e:
            logging.exception("dispatch ob_id=%s", ob_id)
            email_outbox.mark_failed(ob_id, str(e)[:1900])
            r = "failed"
        if r == "sent":
            ok += 1
        elif r == "failed":
            fail += 1
        else:
            skip += 1
    return ok, fail, skip


def main_cli() -> int:
    import argparse as ap

    p = ap.ArgumentParser(description="Reintento COM desde outbox (pending)")
    p.add_argument("--limit", type=int, default=30)
    p.add_argument("--dry-run", action="store_true")
    a = p.parse_args()
    o, f, s = dispatch_pending_com(limit=a.limit, dry_run=a.dry_run)
    print(f"dispatch-com: ok={o} failed={f} dry_skipped={s}")
    return 0 if f == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main_cli())
