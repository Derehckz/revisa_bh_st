"""Construcción de comandos CLI y prerequisitos compartidos (main.py + API)."""
from __future__ import annotations

import os
import sys
from typing import Any

import config
from pipeline_stages import MAX_STEP, MIN_STEP, SCRIPTS

# Fase B: etapas 0–10 habilitadas vía API (correos requieren send=true en params).
API_ENABLED_STAGES: frozenset[int] = frozenset(range(0, MAX_STEP + 1))

EMAIL_STAGES: frozenset[int] = frozenset({1, 5, 7})

# Etapas que leen una hoja de Solicitud.xlsx (elegible en la UI).
SHEET_SELECT_STAGES: frozenset[int] = frozenset({1, 3, 4, 6, 8, 9})


def get_stage(stage_num: int) -> dict | None:
    for s in SCRIPTS:
        if s["num"] == stage_num:
            return s
    return None


def build_period_args(stage: dict, year: str | int | None, month: str | None) -> list[str]:
    """Argumentos de período según contrato de la etapa."""
    extra: list[str] = []
    if stage["accepts"] == "year_month":
        if year:
            extra.extend(["--year", str(year)])
        if month:
            extra.extend(["--month", month])
    elif stage["accepts"] == "mes_ano":
        if month:
            extra.extend(["--mes", month])
        if year:
            extra.extend(["--año", str(year)])
    return extra


def check_prerequisites(stage_num: int, year: str | int | None = None, month: str | None = None) -> None:
    """Verifica pre-requisitos; lanza ValueError si no se cumplen."""
    base_path = os.path.join(config.RAIZ, str(year), month) if year and month else None

    if stage_num == 0:
        return

    if stage_num == 1:
        if not os.path.isfile(config.ARCHIVO_ADJUNTO):
            raise ValueError(f"Archivo adjunto no encontrado: {config.ARCHIVO_ADJUNTO}")
        return

    if stage_num == 2:
        return

    if stage_num == 3:
        if base_path and not any(
            f.endswith(".xlsx")
            for f in os.listdir(base_path)
            if os.path.isfile(os.path.join(base_path, f))
        ):
            raise ValueError(f"No se encontró archivo Excel en {base_path}")
        return

    if stage_num in (4, 5, 6, 7, 8, 9, 10):
        if base_path:
            excel_path = os.path.join(base_path, "Solicitud.xlsx")
            if not os.path.isfile(excel_path):
                raise ValueError(f"Archivo Solicitud.xlsx no encontrado en {base_path}")
        return


def _param_field(
    name: str,
    *,
    type_: str = "boolean",
    label: str = "",
    cli: str | None = None,
    required: bool = False,
    default: Any = None,
    help_text: str = "",
) -> dict[str, Any]:
    return {
        "name": name,
        "type": type_,
        "label": label or name,
        "cli": cli,
        "required": required,
        "default": default,
        "help": help_text,
    }


def _sheet_param_field(canonical_hint: str = "Solicitud") -> dict[str, Any]:
    return _param_field(
        "sheet",
        type_="select_sheet",
        cli="--sheet",
        label="Hoja del Excel a usar",
        required=False,
        help_text=f"Normalmente «{canonical_hint}». Si no eliges, se detecta automáticamente.",
    )


def params_schema_for_stage(stage_num: int) -> list[dict[str, Any]]:
    """Esquema de parámetros para formularios de Operación."""
    sheet_fields = (
        [_sheet_param_field("Resumen Boletas" if stage_num == 9 else "Solicitud")]
        if stage_num in SHEET_SELECT_STAGES
        else []
    )
    if stage_num == 0:
        return [
            _param_field("maestro_file", type_="select_maestro", label="Archivo maestro", required=True),
            _param_field("bd_file", type_="select_bd", label="BD docentes", required=True),
            _param_field("output_file", type_="string", label="Nombre salida", default="Solicitud.xlsx"),
        ]
    if stage_num in (3, 4):
        return [
            _param_field(
                "month_dir",
                type_="string",
                label="Carpeta del período (opcional)",
                required=False,
                help_text="Ej: 2026/Mayo. Si se omite, usa la carpeta del período seleccionado.",
            ),
            _param_field(
                "excel_file",
                type_="string",
                label="Archivo Excel (opcional)",
                required=False,
                help_text="Ej: Solicitud.xlsx",
            ),
        ] + sheet_fields + [
            _param_field("strict", cli="--strict", label="Validación estricta del Excel"),
        ]
    if stage_num == 1:
        return [
            _param_field(
                "month_dir",
                type_="string",
                cli="--month-dir",
                label="Carpeta del período (opcional)",
                required=False,
                help_text="Ej: 2026/Mayo. Si se omite, usa la carpeta del período seleccionado.",
            ),
            _param_field(
                "excel_file",
                type_="string",
                cli="--excel-file",
                label="Archivo Excel (opcional)",
                required=False,
                help_text="Ej: Solicitud.xlsx",
            ),
        ] + sheet_fields + [
            _param_field(
                "send",
                cli="--send",
                label="Enviar correos reales",
                default=False,
                help_text="Desmarcado = solo vista previa. Márcalo para despachar por Outlook.",
            ),
            _param_field("force_resend", cli="--force-resend", label="Forzar reenvío (ignora idempotencia)"),
            _param_field("strict", cli="--strict", label="Validación estricta del Excel"),
            _param_field(
                "fecha_limite_recepcion",
                type_="string",
                cli="--fecha-limite-recepcion",
                label="Fecha límite recepción (correo original)",
                required=False,
                help_text="Ej: 27 Mayo 2026",
            ),
            _param_field(
                "horario_recepcion",
                type_="string",
                cli="--horario-recepcion",
                label="Hora límite recepción (correo original)",
                required=False,
                help_text="Ej: 19:00",
            ),
            _param_field(
                "fecha_limite_recordatorio",
                type_="string",
                cli="--fecha-limite-recordatorio",
                label="Fecha límite recordatorio",
                required=False,
                help_text="Plazo mostrado en correos de recordatorio (puede diferir del original).",
            ),
            _param_field(
                "horario_recordatorio",
                type_="string",
                cli="--horario-recordatorio",
                label="Hora límite recordatorio",
                required=False,
                help_text="Ej: 19:00",
            ),
            _param_field(
                "reminders_only",
                cli="--reminders-only",
                label="Solo recordatorios (no solicitudes originales)",
                default=False,
                help_text="Útil tras el paso 3/5: solo contacta NO RECIBIDO.",
            ),
            _param_field(
                "only_emplids",
                type_="string",
                label="Solo estos RUT (separados por coma)",
                required=False,
                help_text="Reenvío puntual. Para quien ya recibió, marca también forzar reenvío.",
            ),
        ]
    if stage_num == 5:
        return [
            _param_field(
                "send",
                cli="--send",
                label="Enviar confirmaciones OK y observaciones (reenvío)",
                default=False,
                help_text="Desmarcado = solo vista previa. Márcalo para despachar por Outlook.",
            ),
            _param_field("force_resend", cli="--force-resend", label="Forzar reenvío"),
            _param_field(
                "supervision_mode",
                type_="string",
                label="Supervisión (per_mail | batch)",
                default="batch",
                help_text="batch: un solo OK para todos. per_mail: confirma cada correo.",
            ),
        ]
    if stage_num == 7:
        return [
            _param_field(
                "send",
                cli="--send",
                label="Enviar correos de pago",
                default=False,
                help_text="Desmarcado = solo vista previa. Márcalo para despachar por Outlook.",
            ),
            _param_field(
                "fecha_pago",
                type_="string",
                cli="--fecha-pago",
                label="Fecha de pago (dd/mm/aaaa)",
                required=False,
                help_text="Obligatoria si envías correos reales.",
            ),
            _param_field("force_resend", cli="--force-resend", label="Forzar reenvío"),
            _param_field(
                "supervision_mode",
                type_="string",
                label="Supervisión (per_mail | batch)",
                default="batch",
            ),
        ]
    if stage_num == 2:
        return [
            _param_field(
                "fecha_inicio",
                type_="string",
                cli="--fecha-inicio",
                label="Fecha inicio (dd/mm/aaaa)",
                required=True,
            ),
            _param_field(
                "fecha_fin",
                type_="string",
                cli="--fecha-fin",
                label="Fecha fin (dd/mm/aaaa)",
                required=True,
            ),
            _param_field("dry_run", cli="--dry-run", label="Simular (no guardar archivos)"),
        ]
    if stage_num == 6:
        return sheet_fields
    if stage_num == 8:
        return sheet_fields + [
            _param_field(
                "dry_run",
                cli="--dry-run",
                label="Solo simular (no crea carpetas IP/CFT)",
                default=True,
                help_text="Para clasificar de verdad, desmarca esta opción.",
            ),
            _param_field("mover", cli="--mover", label="Mover en lugar de copiar"),
            _param_field(
                "map_csv",
                type_="string",
                cli="--map",
                label="Ruta CSV clasificación (RUT,CFT|IP)",
                required=False,
                help_text="Obligatorio en sesión web supervisada (no en job rápido).",
            ),
            _param_field("no_interactive", cli="--no-interactive", label="Sin prompts (usar con CSV)"),
        ]
    if stage_num == 9:
        return sheet_fields + [
            _param_field(
                "agrupar_archivos",
                cli="--agrupar-archivos",
                label="Copiar PDF/XML bhe_* a carpetas docente",
            ),
        ]
    if stage_num == 10:
        return [
            _param_field("dry_run", cli="--dry-run", label="Simular (no escribir marcadores)"),
            _param_field("force", cli="--force", label="Re-evaluar aunque exista .revisado"),
            _param_field(
                "institucion",
                type_="string",
                cli="--institucion",
                label="Filtrar institución (IP o CFT)",
            ),
        ]
    return []


def validate_stage_params(stage_num: int, params: dict[str, Any]) -> None:
    """Valida parámetros del body API antes de armar el comando."""
    year = params.get("year")
    month = params.get("month")
    if year is not None and month:
        import period_policy

        period_policy.assert_period_open_for_api(year, month)

    schema = {f["name"]: f for f in params_schema_for_stage(stage_num)}
    for name, field in schema.items():
        if field.get("required") and not params.get(name):
            raise ValueError(f"Falta parámetro obligatorio: {name}")

    if stage_num == 7 and params.get("send") and not params.get("fecha_pago"):
        raise ValueError("fecha_pago es obligatoria cuando send=true en el paso 7")

    if stage_num == 0:
        import stage_interactive_options

        solicitud = os.path.join(config.RAIZ, str(year), str(month), "Solicitud.xlsx")
        if (
            year is not None
            and month
            and os.path.isfile(solicitud)
            and stage_interactive_options._solicitud_tiene_envios(solicitud)
            and not params.get("confirm_overwrite_sent")
        ):
            raise ValueError(
                "Ya hay correos enviados en este mes. Regenerar la solicitud borra esas marcas. "
                "Confirma la regeneración solo si es necesario."
            )

    if stage_num == 2:
        if not params.get("fecha_inicio") or not params.get("fecha_fin"):
            raise ValueError("fecha_inicio y fecha_fin son obligatorias para el paso 2")


def validate_interactive_params(stage_num: int, params: dict[str, Any]) -> None:
    """Validación extra para sesiones WebSocket supervisadas."""
    validate_stage_params(stage_num, params)

    if stage_num == 8:
        year = params.get("year")
        month = params.get("month")
        map_csv = str(params.get("map_csv") or "").strip()
        if year is None or not month:
            raise ValueError("year y month son obligatorios para el paso 8")
        if not map_csv:
            raise ValueError(
                "Etapa 8 (web supervisada): indique map_csv (CSV RUT,CFT|IP). "
                "Genérelo con herramientas/generar_map_ip_cft.py si falta."
            )
        import map_ip_cft

        # Genera map_ip_cft.csv si apunta al default y falta; rechaza Contabilidad_pagos.csv
        abs_path = map_ip_cft.ensure_map_for_period(year, month, map_csv)
        # Relativa a BH_RAIZ: Stage8Context.from_api_params la vuelve a resolver
        try:
            rel = os.path.relpath(abs_path, config.RAIZ).replace("\\", "/")
            params["map_csv"] = rel
        except ValueError:
            params["map_csv"] = abs_path


def _apply_schema_flags(stage_num: int, params: dict[str, Any], extra: list[str], *, repo_root: str) -> None:
    for field in params_schema_for_stage(stage_num):
        name = field["name"]
        cli = field.get("cli")
        if not cli:
            continue
        type_ = field.get("type", "boolean")
        val = params.get(name)
        if type_ == "boolean":
            if val:
                extra.append(cli)
        elif type_ == "string" and val:
            if name == "map_csv":
                path = str(val)
                if not os.path.isabs(path):
                    path = os.path.join(config.RAIZ, path)
                extra.extend([cli, path])
            else:
                extra.extend([cli, str(val)])


def _solo_nombre(nombre: Any, campo: str) -> str:
    base = os.path.basename(str(nombre or "").replace("\\", "/").strip())
    if not base or base in (".", ".."):
        raise ValueError(f"{campo} inválido")
    return base


def rutas_paso0(
    year: int | str,
    month: str,
    *,
    maestro_file: Any = None,
    bd_file: Any = None,
    output_file: Any = None,
) -> dict[str, str | None]:
    """Rutas del paso 0 confinadas: maestro y salida en la carpeta del mes, BD en la raíz."""
    from db.period_label import normalizar_mes

    mes = normalizar_mes(month)
    if mes is None or not str(year).strip().isdigit():
        raise ValueError("year y month deben ser un período válido para el paso 0")
    month_dir = os.path.join(config.RAIZ, str(year).strip(), mes)
    salida = None
    if output_file:
        nombre = _solo_nombre(output_file, "output_file")
        if not nombre.lower().endswith(".xlsx"):
            nombre = "Solicitud.xlsx"
        salida = os.path.join(month_dir, nombre)
    return {
        "month_dir": month_dir,
        "maestro": os.path.join(month_dir, _solo_nombre(maestro_file, "maestro_file")) if maestro_file else None,
        "bd": os.path.join(config.RAIZ, _solo_nombre(bd_file, "bd_file")) if bd_file else None,
        "salida": salida,
    }


def build_stage_extra_args(stage_num: int, params: dict[str, Any], *, repo_root: str) -> list[str]:
    """Flags adicionales por etapa (parámetros del body API)."""
    validate_stage_params(stage_num, params)
    extra: list[str] = []

    if stage_num == 0:
        maestro_file = params.get("maestro_file")
        bd_file = params.get("bd_file")
        if not maestro_file or not bd_file:
            raise ValueError("maestro_file y bd_file son obligatorios para el paso 0")
        year = params.get("year")
        month = params.get("month")
        if year is None or not month:
            raise ValueError("year y month son obligatorios para el paso 0")
        rutas = rutas_paso0(
            year,
            month,
            maestro_file=maestro_file,
            bd_file=bd_file,
            output_file=params.get("output_file"),
        )
        if not os.path.isfile(rutas["maestro"]):
            raise FileNotFoundError(f"No existe archivo maestro: {rutas['maestro']}")
        if not os.path.isfile(rutas["bd"]):
            raise FileNotFoundError(f"No existe BD docentes: {rutas['bd']}")
        extra.extend(
            ["--archivo-maestro", os.path.basename(rutas["maestro"]), "--ruta-bd", rutas["bd"]]
        )
        if rutas["salida"]:
            extra.extend(["--ruta-salida", rutas["salida"]])
        csv_nuevos = params.get("csv_nuevos_docentes")
        if csv_nuevos:
            extra.extend(["--csv-nuevos-docentes", str(csv_nuevos)])
        return extra

    _apply_schema_flags(stage_num, params, extra, repo_root=repo_root)

    if stage_num == 8 and params.get("map_csv") and not params.get("no_interactive"):
        extra.append("--no-interactive")

    return extra


def primary_output_for_stage(stage_num: int, year: int | str, month: str, params: dict[str, Any] | None = None) -> str | None:
    """Ruta del artefacto principal tras éxito (para descarga en UI)."""
    month_dir = os.path.join(config.RAIZ, str(year), month)
    params = params or {}
    if stage_num == 0:
        name = params.get("output_file") or "Solicitud.xlsx"
        return os.path.join(month_dir, name)
    if stage_num in (1, 3, 4, 5, 6, 7, 8, 9):
        path = os.path.join(month_dir, "Solicitud.xlsx")
        return path if os.path.isfile(path) else None
    if stage_num == 10:
        path = os.path.join(month_dir, "revision_carpetas.xlsx")
        return path if os.path.isfile(path) else None
    return None


def build_stage_command(
    repo_root: str,
    stage_num: int,
    *,
    year: str | int | None = None,
    month: str | None = None,
    params: dict[str, Any] | None = None,
    api_mode: bool = False,
) -> list[str]:
    """
    Lista argv para ejecutar una etapa.

    En api_mode añade --yes (scripts con register_non_interactive_cli).
    """
    stage = get_stage(stage_num)
    if not stage:
        raise ValueError(f"Etapa inválida: {stage_num} (rango {MIN_STEP}-{MAX_STEP})")

    script_path = stage["file"]
    if not os.path.isabs(script_path):
        script_path = os.path.join(repo_root, script_path)

    cmd = [sys.executable, "-X", "utf8", script_path]
    cmd.extend(build_period_args(stage, year, month))
    if params:
        cmd.extend(build_stage_extra_args(stage_num, params, repo_root=repo_root))
    if api_mode:
        cmd.append("--yes")
    return cmd


def list_stages_metadata() -> list[dict[str, Any]]:
    """Metadatos de etapas para GET /operations/stages."""
    out: list[dict[str, Any]] = []
    for s in SCRIPTS:
        num = s["num"]
        out.append(
            {
                "stage_num": num,
                "file": s["file"],
                "description": s["desc"],
                "accepts": s["accepts"],
                "optional_in_full_run": s.get("optional_in_full_run", False),
                "enabled_for_api": num in API_ENABLED_STAGES,
                "is_email_stage": num in EMAIL_STAGES,
                "interactive_supervised": True,
            }
        )
    return out
