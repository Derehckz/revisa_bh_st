"""Envío / previsualización correos de pago (etapa 7)."""
from __future__ import annotations

import logging
import time
from typing import Any


import email_templates as templates
import mail_ledger
import utils
from interaction.exceptions import SessionCancelled
from interaction.port import InteractionPort, PromptRequest
from interaction.types import InteractionKind, SupervisionMode
import bh_outlook_mail
from db import email_repository
from domain import money

STAGE_ID = "script7.pago_send"
EMAIL_COPIA = ""


normalizar_monto_liquido = money.liquido_a_pesos


normalizar_nro_cuenta = money.cuenta_para_clave


def build_item_key(
    mes_año_pago: str,
    rut,
    correo: str,
    codigo_origen: str,
    n_boleta,
    tipo_cuenta,
    nro_cuenta: str,
    monto: int,
) -> str:
    return (
        f"{mes_año_pago}|{rut}|{correo}|{codigo_origen}|{n_boleta}|{tipo_cuenta}|{nro_cuenta}|{monto}"
    ).lower()


def codigo_origen_fila(fila) -> str:
    return str(
        fila.get(
            "LOCATION",
            fila.get("CODIGO", fila.get("INS", fila.get("Ubicación", ""))),
        )
    ).strip()


def numero_boleta_fila(fila):
    return fila.get("Boleta", fila.get("Número Boleta", ""))


def item_key_desde_fila(fila, mes_año_pago: str) -> str:
    """Clave de idempotencia de una fila de la hoja Pagos."""
    return build_item_key(
        mes_año_pago,
        fila.get("ID", ""),
        str(fila.get("MAIL", "")).strip(),
        codigo_origen_fila(fila),
        numero_boleta_fila(fila),
        fila.get("FORMA PAGO", ""),
        normalizar_nro_cuenta(fila.get("NªCUENTA", "")),
        normalizar_monto_liquido(fila.get("LÍQUIDO", 0)),
    )


def _preview_payload(
    *,
    idx: int,
    nombre,
    correo: str,
    monto_correo: str,
    asunto: str,
    cuerpo_html: str,
    item_key: str,
) -> dict[str, Any]:
    return {
        "index": idx,
        "tipo": "pago",
        "docente": {"name": str(nombre), "email": correo, "monto": monto_correo},
        "mail": {
            "to": correo,
            "cc": EMAIL_COPIA or "",
            "subject": asunto,
            "html_body": cuerpo_html,
        },
        "idempotency_key": item_key,
        "cli_summary": f"{nombre} <{correo}> — {monto_correo}",
    }


def procesar_correos(
    ui: InteractionPort,
    df,
    *,
    mes_año_pago: str,
    fecha_pago: str,
    allow_send: bool,
    force_resend: bool,
    supervision_mode: SupervisionMode,
    outlook,
    ruta_excel: str,
    dispatch_outbox: dict[int, int] | None = None,
    dispatch_only_indices: set[int] | None = None,
) -> dict[str, int]:
    stats = {"sent": 0, "failed": 0, "skipped": 0, "previewed": 0}
    pending = [
        idx
        for idx, fila in df.iterrows()
        if utils.validar_email(str(fila.get("MAIL", "")).strip())
        and "enviado" not in str(fila.get("Correo Enviado", "")).strip().lower()
    ]
    total = len(pending)

    for pos, idx in enumerate(pending, start=1):
        ui.progress(pos, total, label="Pagos")
        fila = df.loc[idx]
        try:
            ix = int(idx)
        except (TypeError, ValueError):
            ix = idx
        if dispatch_only_indices is not None and ix not in dispatch_only_indices:
            continue

        correo = str(fila.get("MAIL", "")).strip()
        nombre = fila.get("Nombre", "")
        rut = fila.get("ID", "")
        banco = fila.get("BANCO", "")
        tipo_cuenta = fila.get("FORMA PAGO", "")
        nro_cuenta = normalizar_nro_cuenta(fila.get("NªCUENTA", ""))
        n_boleta = numero_boleta_fila(fila)
        monto = normalizar_monto_liquido(fila.get("LÍQUIDO", 0))
        monto_correo = f"${monto:,.0f}".replace(",", ".")

        item_key = item_key_desde_fila(fila, mes_año_pago)
        if not force_resend and mail_ledger.was_sent(STAGE_ID, item_key):
            df.at[idx, "Correo Enviado"] = "⏭ Omitido por idempotencia"
            stats["skipped"] += 1
            continue

        asunto = templates.generar_asunto_pago(nombre, mes_año_pago)
        cuerpo_html = templates.generar_cuerpo_pago(
            nombre=nombre,
            mes_año_pago=mes_año_pago,
            fecha_pago=fecha_pago,
            banco=banco,
            tipo_cuenta=tipo_cuenta,
            nro_cuenta=nro_cuenta,
            monto=monto,
        )
        preview = _preview_payload(
            idx=ix,
            nombre=nombre,
            correo=correo,
            monto_correo=monto_correo,
            asunto=asunto,
            cuerpo_html=cuerpo_html,
            item_key=item_key,
        )

        if not allow_send:
            ui.emit("mail.preview", preview)
            if supervision_mode == SupervisionMode.PER_MAIL:
                resp = ui.ask(
                    PromptRequest(
                        kind=InteractionKind.MAIL_REVIEW,
                        title="Vista previa pago",
                        message=f"{nombre} — {monto_correo} (sin envío)",
                        payload=preview,
                    )
                )
                if resp.action == "cancel":
                    raise SessionCancelled()
                if resp.action == "skip":
                    stats["skipped"] += 1
                    continue
            stats["previewed"] += 1
            continue

        if supervision_mode == SupervisionMode.PER_MAIL:
            ui.emit("mail.preview", preview)
            resp = ui.ask(
                PromptRequest(
                    kind=InteractionKind.MAIL_REVIEW,
                    title="Confirmar pago",
                    message=f"¿Enviar correo de pago a {nombre}?",
                    payload=preview,
                )
            )
            if resp.action == "cancel":
                raise SessionCancelled()
            if resp.action == "skip":
                stats["skipped"] += 1
                continue

        if dispatch_outbox is not None and ix in dispatch_outbox:
            ob_id = dispatch_outbox[ix]
        else:
            ob_id = mail_ledger.record_pending(
                STAGE_ID,
                item_key,
                {"to": correo, "boleta": str(n_boleta), "monto": monto, "fecha_pago": fecha_pago},
            )
        try:
            if not bh_outlook_mail.send_html_mail_with_backoff(
                outlook,
                to=correo,
                cc=EMAIL_COPIA,
                subject=asunto,
                html_body=cuerpo_html,
                max_attempts=3,
                base_delay_s=1.5,
                backoff_factor=1.5,
                log_context=f"script7 fila={ix + 1}",
            ):
                raise RuntimeError("No se pudo enviar tras reintentos COM")
            mail_ledger.mark_outbox_sent(ob_id)
            df.at[idx, "Correo Enviado"] = "✅ Enviado"
            mail_ledger.mark_sent(STAGE_ID, item_key, details=f"boleta={n_boleta}")
            stats["sent"] += 1
            _registrar_envio_pago(correo, asunto, mes_año_pago, rut, n_boleta, estado="ENVIADO")
            time.sleep(1)
        except Exception as e:
            mail_ledger.mark_outbox_failed(ob_id, str(e))
            df.at[idx, "Correo Enviado"] = f"❌ Error: {e}"
            stats["failed"] += 1
            _registrar_envio_pago(
                correo, asunto, mes_año_pago, rut, n_boleta, estado="ERROR", error_detalle=str(e)
            )

    return stats


def _registrar_envio_pago(correo, asunto, mes_año_pago, rut, n_boleta, *, estado, error_detalle=None) -> None:
    from db.period_label import leer_etiqueta
    from stages.stage7.payment_projection import buscar_boleta_pagada

    try:
        boleta_id = docente_id = None
        periodo = leer_etiqueta(mes_año_pago)
        if periodo is not None:
            boleta_id, docente_id = buscar_boleta_pagada(periodo[0], periodo[1], rut, n_boleta)
        email_repository.save_email_event(
            tipo_envio="pago",
            to_email=correo,
            cc_email=EMAIL_COPIA or None,
            subject=asunto,
            estado=estado,
            error_detalle=error_detalle,
            periodo_label=mes_año_pago,
            boleta_id=boleta_id,
            docente_id=docente_id,
        )
    except Exception as exc:
        logging.warning("No se registró en la base el correo de pago: %s", exc)
