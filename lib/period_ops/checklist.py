"""Prerrequisitos, advertencias y salidas esperadas de cada etapa."""
from __future__ import annotations

import os
from typing import Any

import config
import stage_commands
from period_ops._comun import month_dir
from period_ops.pasos_boletas import avance_pasos_boletas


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
    month_path = month_dir(year, month)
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
    month_path = month_dir(year, month)
    if stage_num in stage_commands.EMAIL_STAGES:
        warnings.append(
            {
                "code": "EMAIL_STAGE",
                "message": "Etapa de correo: sin «Enviar correos reales» solo analiza/previsualiza.",
            }
        )
    if stage_num == 6:
        try:
            info = avance_pasos_boletas(year, month)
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
