"""Envío de correos etapa 1 (lógica de negocio sin Rich)."""
from __future__ import annotations

import logging
import os
import sys
import time
from typing import Any
from collections.abc import Callable

import config
import email_templates as templates
import mail_ledger
import reminder_policy
import utils
from db import email_repository
from domain.glosa import es_provisionado
from interaction.exceptions import SessionCancelled
from interaction.port import InteractionPort, PromptRequest
from interaction.types import InteractionKind, SupervisionMode
from outlook_utils import conectar_outlook_app
import bh_outlook_mail

_CONFIRM_TIMEOUT_S = 20.0
_MAX_UNCONFIRMED_STREAK = 3

_parse_recordatorio_count = reminder_policy.parse_recordatorio_count


es_glosa_provisionado = es_provisionado


def filas_sin_correo_valido(df, indices) -> list[dict[str, Any]]:
    """Filas del lote cuyo Email_Docente no se puede usar para enviar."""
    out: list[dict[str, Any]] = []
    if df is None or indices is None:
        return out
    has_email = "Email_Docente" in df.columns
    has_name = "NAME" in df.columns
    has_emplid = "EMPLID" in df.columns
    for idx in indices:
        raw = df.at[idx, "Email_Docente"] if has_email else ""
        email = utils.email_from_cell(raw)
        motivo = ""
        if not utils.validar_email(email):
            motivo = "formato"
        elif utils.dominio_correo_estado(email) is False:
            motivo = "dominio"
        if not motivo:
            continue
        out.append(
            {
                "index": int(idx),
                "fila": int(idx) + 1,
                "name": str(df.at[idx, "NAME"]) if has_name else "",
                "emplid": str(df.at[idx, "EMPLID"]) if has_emplid else "",
                "email": email or "(vacío)",
                "motivo": motivo,
            }
        )
    return out


def announce_invalid_emails(ui: InteractionPort, df, indices) -> list[dict[str, Any]]:
    """Avisa en UI las filas sin correo válido. No bloquea; el envío las omite."""
    invalidos = filas_sin_correo_valido(df, indices)
    if not invalidos:
        return []
    ui.log(
        f"{len(invalidos)} fila(s) sin correo válido: no se enviarán. "
        "Completa el docente en Docentes (correo y sede). Al guardar se actualiza la Solicitud del mes abierto.",
        level="warning",
    )
    ui.table(
        "Sin correo válido (no se envían)",
        [
            (
                f"{it['name']} ({it['emplid']})",
                it["email"] + (" · dominio inexistente" if it.get("motivo") == "dominio" else ""),
            )
            for it in invalidos
        ],
    )
    return invalidos


def build_mail_item_key(
    año: int,
    mes: str,
    rut_docente,
    rut_razon,
    email: str,
    *,
    recordatorio_num: int | None = None,
    provisionado: bool = False,
    glosa: object | None = None,
) -> str:
    """
    Clave de idempotencia del correo de solicitud.

    Incluye `|prov` cuando la fila es provisionada, para no colisionar con la
    boleta normal del mismo docente/mes/RUT razón (arrastre crea fila aparte).
    """
    rr = utils.normalizar_rut_con_dv(rut_razon)
    base = f"{año}|{mes}|{rut_docente}|{rr}|{email}".lower()
    is_prov = bool(provisionado) or (glosa is not None and es_glosa_provisionado(glosa))
    if is_prov:
        base = f"{base}|prov"
    if recordatorio_num is not None:
        return f"{base}|r{recordatorio_num}"
    return base


def _mail_preview_payload(
    df,
    idx: int,
    tipo: str,
    *,
    asunto: str,
    cuerpo_html: str,
    email: str,
    cc_combined: str,
    item_key: str,
    already_sent: bool,
) -> dict[str, Any]:
    row = df.loc[idx]
    monto_raw = row["CUS_TOT_HON"] if "CUS_TOT_HON" in df.columns else None
    return {
        "index": int(idx),
        "tipo": tipo,
        "docente": {
            "name": str(row.get("NAME", "")),
            "email": str(email),
            "rut": str(row.get("EMPLID", "")),
            "rut_razon": str(row.get("RUT RAZON", "")),
            "monto": templates._format_monto(monto_raw),
        },
        "mail": {
            "to": email,
            "cc": cc_combined,
            "subject": asunto,
            "html_body": cuerpo_html,
            "attachment": os.path.basename(config.ARCHIVO_ADJUNTO) if tipo == "original" else None,
        },
        "idempotency_key": item_key,
        "already_sent": already_sent,
        "cli_summary": (
            f"{row.get('NAME')} <{email}> — {asunto}"
            + (" [ya enviado]" if already_sent else "")
        ),
    }


def enviar_correos(
    ui: InteractionPort,
    df,
    indices,
    *,
    tipo: str = "original",
    force_resend: bool = False,
    allow_send: bool = True,
    supervision_mode: SupervisionMode = SupervisionMode.BATCH,
    outbox_ids_by_index: dict[int, int] | None = None,
    fecha_limite_recepcion: str | None = None,
    horario_recepcion: str | None = None,
    fecha_limite_recordatorio: str | None = None,
    horario_recordatorio: str | None = None,
    persist_excel: Callable[[], bool] | None = None,
) -> dict[str, int]:
    """Envía correos; devuelve contadores {sent, skipped, failed, omitted, unconfirmed}."""
    stats = {"sent": 0, "skipped": 0, "failed": 0, "omitted": 0, "unconfirmed": 0}
    if not allow_send or len(indices) == 0:
        return stats

    outlook = conectar_outlook_app()
    columna_envio = "Correo Enviado"
    if columna_envio not in df.columns:
        df[columna_envio] = ""
    df[columna_envio] = df[columna_envio].astype(object)
    tipo_envio_db = "SOLICITUD" if tipo == "original" else "RECORDATORIO"
    stage_id = f"script1.mail_send.{tipo}"
    total = len(indices)
    unconfirmed_streak = 0

    def _persist() -> None:
        if persist_excel is None:
            return
        if not persist_excel():
            ui.log("No se pudo guardar la marca en el Excel tras este correo.", level="error")

    for pos, idx in enumerate(indices, start=1):
        ui.progress(pos, total, label=f"Enviando ({tipo})")
        try:
            row = df.loc[idx]
            nombre_completo = row["NAME"]
            rut_docente = row["EMPLID"]
            rut_razon = row["RUT RAZON"]
            razon_social = row["NOMBRE RAZON"]
            direccion_razon = row["DireccionRazon"]
            glosa = row["GLOSA"]
            monto = row["CUS_TOT_HON"]
            email = utils.email_from_cell(row["Email_Docente"])
            email_dp = row.get("Email_DP")
            mes = str(row["MONTH"]).upper()
            año = int(row["YEAR"])

            asunto = templates.generar_asunto_solicitud(tipo, mes, año, rut_docente, nombre_completo)
            cuerpo_html = templates.generar_cuerpo_solicitud(
                tipo=tipo,
                nombre_completo=nombre_completo,
                rut_docente=rut_docente,
                rut_razon=rut_razon,
                razon_social=razon_social,
                direccion_razon=direccion_razon,
                glosa=glosa,
                monto=monto,
                email_dp=email_dp,
                mes=mes,
                año=año,
                fecha_limite_recepcion=fecha_limite_recepcion,
                horario_recepcion=horario_recepcion,
                fecha_limite_recordatorio=fecha_limite_recordatorio,
                horario_recordatorio=horario_recordatorio,
            )

            cc_list = [config.EMAIL_XML_2] if config.EMAIL_XML_2 else []
            if isinstance(email_dp, str) and utils.validar_email(email_dp):
                cc_list.append(email_dp)
            cc_combined = "; ".join(cc_list)

            dominio_ok = utils.dominio_correo_estado(email) if utils.validar_email(email) else False
            if not utils.validar_email(email) or dominio_ok is False:
                motivo = "dominio inexistente" if dominio_ok is False and utils.validar_email(email) else "inválido"
                df.at[idx, columna_envio] = f"❌ Correo {motivo} ({tipo})"
                nombre = str(nombre_completo or "").strip() or "(sin nombre)"
                rut = str(rut_docente or "").strip()
                ui.log(
                    f"Correo {motivo} ({tipo}) fila {idx + 1}: {nombre} ({rut})",
                    level="warning",
                )
                stats["failed"] += 1
                _persist()
                continue

            if tipo == "recordatorio":
                recordatorio_num = _parse_recordatorio_count(df.at[idx, "Recordatorios Enviados"]) + 1
                item_key = build_mail_item_key(
                    año,
                    mes,
                    rut_docente,
                    rut_razon,
                    email,
                    recordatorio_num=recordatorio_num,
                    glosa=glosa,
                )
            else:
                item_key = build_mail_item_key(
                    año, mes, rut_docente, rut_razon, email, glosa=glosa
                )

            already_sent = not force_resend and mail_ledger.was_sent(stage_id, item_key)
            if already_sent:
                label = "provisionado" if es_glosa_provisionado(glosa) else tipo
                df.at[idx, columna_envio] = f"⏭ Omitido por idempotencia ({label})"
                ui.log(
                    f"Omitido (idempotencia): fila {idx + 1} RUT razón {rut_razon}"
                    + (" [provisionado]" if es_glosa_provisionado(glosa) else ""),
                    level="warning",
                )
                stats["omitted"] += 1
                _persist()
                continue

            preview = _mail_preview_payload(
                df,
                idx,
                tipo,
                asunto=asunto,
                cuerpo_html=cuerpo_html,
                email=email,
                cc_combined=cc_combined,
                item_key=item_key,
                already_sent=False,
            )

            if supervision_mode == SupervisionMode.PER_MAIL:
                ui.emit("mail.preview", preview)
                resp = ui.ask(
                    PromptRequest(
                        kind=InteractionKind.MAIL_REVIEW,
                        title="Confirmar envío",
                        message=f"¿Enviar correo a {nombre_completo}?",
                        payload=preview,
                    )
                )
                if resp.action == "cancel":
                    raise SessionCancelled()
                if resp.action == "skip":
                    stats["skipped"] += 1
                    ui.emit("mail.skipped", {"index": int(idx), "email": email})
                    continue

            if mail_ledger.report_attempt("script1.mail_attempt", item_key):
                logging.warning("Reintento detectado (solo reporte): fila %s", idx + 1)

            if outbox_ids_by_index is not None and idx in outbox_ids_by_index:
                ob_id = outbox_ids_by_index[idx]
            else:
                ob_id = mail_ledger.record_pending(
                    stage_id, item_key, {"tipo": tipo, "to": email, "asunto": asunto}
                )

            enviado = bh_outlook_mail.send_html_mail_with_backoff(
                outlook,
                to=email,
                cc=cc_combined,
                subject=asunto,
                html_body=cuerpo_html,
                attachment_path=config.ARCHIVO_ADJUNTO if tipo == "original" else None,
                max_attempts=3,
                base_delay_s=2.0,
                backoff_factor=1.5,
                log_context=f"script1 {tipo} fila {idx + 1}",
            )

            confirmado = True
            if enviado and sys.platform == "darwin":
                import outlook_mac

                confirmado = outlook_mac.wait_until_sent(
                    asunto,
                    email,
                    require_attachment=(tipo == "original"),
                    timeout_s=_CONFIRM_TIMEOUT_S,
                )

            if enviado and confirmado:
                unconfirmed_streak = 0
                mail_ledger.mark_outbox_sent(ob_id)
                if tipo == "original":
                    df.at[idx, columna_envio] = "✅ Enviado (original)"
                else:
                    prev_count = _parse_recordatorio_count(df.at[idx, "Recordatorios Enviados"])
                    new_count = prev_count + 1
                    df.at[idx, "Recordatorios Enviados"] = new_count
                    df.at[idx, columna_envio] = f"✅ Enviado (recordatorio #{new_count})"
                mail_ledger.mark_sent(stage_id, item_key, details=f"asunto={asunto}")
                ui.log(f"Correo ({tipo}) confirmado en Elementos enviados (fila {idx + 1})", level="success")
                ui.emit("mail.sent", {"index": int(idx), "tipo": tipo})
                _persist()
                email_repository.save_email_event(
                    tipo_envio=tipo_envio_db,
                    to_email=email,
                    cc_email=cc_combined,
                    subject=asunto,
                    estado="ENVIADO",
                    year=año,
                    month=mes,
                    fila=row.to_dict(),
                )
                stats["sent"] += 1
            elif enviado:
                # El envío pudo salir, pero Enviados todavía no lo muestra. La marca del Excel
                # evita reenviar a ciegas; la idempotencia se fija recién al confirmar
                # (ver reconciliar_pendientes_confirmacion), así la fila queda reintentable.
                unconfirmed_streak += 1
                mail_ledger.mark_outbox_sent(ob_id)
                df.at[idx, columna_envio] = f"⏳ Pendiente de confirmar en Outlook ({tipo})"
                ui.log(
                    f"Correo ({tipo}) salió de Outlook pero Elementos enviados aún no lo muestra "
                    f"(fila {idx + 1}). No se reenvía.",
                    level="warning",
                )
                ui.emit("mail.unconfirmed", {"index": int(idx), "tipo": tipo})
                stats["unconfirmed"] += 1
                _persist()
                if unconfirmed_streak >= _MAX_UNCONFIRMED_STREAK:
                    ui.log(
                        "Se detiene el lote: Outlook no está confirmando los envíos en Elementos enviados. "
                        "Espera a que termine de sincronizar y vuelve a ejecutar el paso. "
                        "Las filas pendientes de confirmar no se reenvían solas.",
                        level="error",
                    )
                    break
            else:
                unconfirmed_streak = 0
                mail_ledger.mark_outbox_failed(ob_id, "No se pudo enviar después de 3 intentos")
                df.at[idx, columna_envio] = f"❌ Error envío ({tipo})"
                ui.log(f"Error envío ({tipo}) fila {idx + 1}", level="error")
                ui.emit("mail.failed", {"index": int(idx), "tipo": tipo})
                _persist()
                email_repository.save_email_event(
                    tipo_envio=tipo_envio_db,
                    to_email=email,
                    cc_email=cc_combined,
                    subject=asunto,
                    estado="ERROR",
                    error_detalle="No se pudo enviar después de 3 intentos",
                    year=año,
                    month=mes,
                    fila=row.to_dict(),
                )
                stats["failed"] += 1

            time.sleep(1.5)

        except SessionCancelled:
            raise
        except Exception as e:
            df.at[idx, columna_envio] = f"❌ Error: {e} ({tipo})"
            ui.log(f"Fila {idx + 1}: {e} ({tipo})", level="error")
            stats["failed"] += 1
            _persist()

    return stats


def _asunto_fila(df, idx, tipo: str) -> str:
    row = df.loc[idx]
    mes = str(row["MONTH"]).upper()
    año = int(row["YEAR"])
    return templates.generar_asunto_solicitud(tipo, mes, año, row["EMPLID"], row["NAME"])


def reconciliar_rebotes(ui: InteractionPort, df, *, tipo: str = "original") -> int:
    """Marca como rebote las filas cuyo destinatario volvió como no entregado."""
    if sys.platform != "darwin" or df is None or "Email_Docente" not in df.columns:
        return 0
    import outlook_mac

    fallos = outlook_mac.list_delivery_failures()
    if fallos is None:
        ui.log("No se pudieron leer los rebotes de Outlook.", level="warning")
        return 0
    if not fallos:
        return 0

    columna = "Correo Enviado"
    if columna not in df.columns:
        df[columna] = ""
    stage_id = f"script1.mail_send.{tipo}"
    marcadas = 0
    for idx in df.index:
        email = utils.email_from_cell(df.at[idx, "Email_Docente"]).lower()
        if not email:
            continue
        try:
            asunto = _asunto_fila(df, idx, tipo)
        except Exception:
            continue
        hit = False
        for fallo in fallos:
            blob = f"{fallo.get('subject') or ''}\n{fallo.get('body') or ''}".lower()
            if asunto.lower() in blob and email in blob:
                hit = True
                break
        if not hit:
            continue
        marca = str(df.at[idx, columna] or "")
        if "rebote" in marca.lower():
            continue
        df.at[idx, columna] = f"❌ Rebote ({tipo})"
        rut_razon = df.at[idx, "RUT RAZON"] if "RUT RAZON" in df.columns else ""
        item_key = build_mail_item_key(
            int(df.at[idx, "YEAR"]),
            str(df.at[idx, "MONTH"]),
            df.at[idx, "EMPLID"],
            rut_razon,
            email,
            glosa=df.at[idx, "GLOSA"] if "GLOSA" in df.columns else None,
        )
        mail_ledger.clear_sent(stage_id, item_key)
        nombre = str(df.at[idx, "NAME"] or "").strip() or "(sin nombre)"
        ui.log(
            f"Rebote ({tipo}) fila {int(idx) + 1}: {nombre}. Corrige el correo en Docentes y vuelve a enviar solo esa fila.",
            level="error",
        )
        marcadas += 1
    if marcadas:
        ui.log(f"{marcadas} fila(s) quedaron como rebote y ya no figuran como enviadas.", level="error")
    return marcadas


def _item_key_fila(df, idx, tipo: str, email: str) -> str:
    recordatorio_num = None
    if tipo == "recordatorio":
        previo = df.at[idx, "Recordatorios Enviados"] if "Recordatorios Enviados" in df.columns else 0
        recordatorio_num = _parse_recordatorio_count(previo) + 1
    return build_mail_item_key(
        int(df.at[idx, "YEAR"]),
        str(df.at[idx, "MONTH"]).upper(),
        df.at[idx, "EMPLID"],
        df.at[idx, "RUT RAZON"] if "RUT RAZON" in df.columns else "",
        email,
        recordatorio_num=recordatorio_num,
        glosa=df.at[idx, "GLOSA"] if "GLOSA" in df.columns else None,
    )


def reconciliar_pendientes_confirmacion(ui: InteractionPort, df, *, tipo: str = "original") -> int:
    """Revisa los envíos que quedaron pendientes de confirmar en Outlook.

    - Si Enviados ya los muestra: se marcan enviados y se fija la idempotencia.
    - Si Enviados no tiene rastro del mensaje: la fila queda libre para reenviarse.
    - Si sigue sincronizando (o no se pudo leer): no se toca.

    Devuelve cuántas filas cambiaron.
    """
    if sys.platform != "darwin" or df is None or "Correo Enviado" not in df.columns:
        return 0
    import outlook_mac

    cambiadas = 0
    for idx in df.index:
        marca = str(df.at[idx, "Correo Enviado"] or "").lower()
        if "pendiente de confirmar" not in marca:
            continue
        tipo_fila = "recordatorio" if "recordatorio" in marca else tipo
        email = utils.email_from_cell(df.at[idx, "Email_Docente"]) if "Email_Docente" in df.columns else ""
        try:
            asunto = _asunto_fila(df, idx, tipo_fila)
            item_key = _item_key_fila(df, idx, tipo_fila, email)
        except Exception:
            continue
        estado = outlook_mac.sent_message_status(
            asunto, email, require_attachment=(tipo_fila == "original")
        )
        stage_id = f"script1.mail_send.{tipo_fila}"
        if estado == "missing":
            mail_ledger.clear_sent(stage_id, item_key)
            df.at[idx, "Correo Enviado"] = f"⚠ No confirmado en Outlook ({tipo_fila}); se puede reenviar"
            ui.log(
                f"Fila {int(idx) + 1}: el correo no aparece en Elementos enviados; queda disponible para reenviar.",
                level="warning",
            )
            cambiadas += 1
            continue
        if estado != "ready":
            continue
        if tipo_fila == "original":
            df.at[idx, "Correo Enviado"] = "✅ Enviado (original)"
        else:
            nuevo = _parse_recordatorio_count(df.at[idx, "Recordatorios Enviados"]) + 1
            df.at[idx, "Recordatorios Enviados"] = nuevo
            df.at[idx, "Correo Enviado"] = f"✅ Enviado (recordatorio #{nuevo})"
        mail_ledger.mark_sent(stage_id, item_key, details=f"asunto={asunto};confirmado_despues")
        ui.log(f"Confirmado en Elementos enviados: fila {int(idx) + 1}", level="success")
        cambiadas += 1
    return cambiadas
