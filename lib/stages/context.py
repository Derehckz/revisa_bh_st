"""Contexto de ejecución por etapa."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from interaction.types import SupervisionMode


@dataclass
class Stage1Context:
    year: str | None = None
    month: str | None = None
    month_dir: str | None = None
    excel_file: str | None = None
    sheet: str | None = None
    strict: bool = False
    force_resend: bool = False
    fecha_limite_recepcion: str | None = None
    horario_recepcion: str | None = None
    fecha_limite_recordatorio: str | None = None
    horario_recordatorio: str | None = None
    allow_send: bool = False
    supervision_mode: SupervisionMode = SupervisionMode.BATCH
    supervised: bool = False
    streamlined: bool = False
    reminders_only: bool = False
    only_emplids: list[str] | None = None

    @classmethod
    def from_args(cls, args: Any) -> "Stage1Context":
        import utils

        allow_send = (not utils.is_non_interactive()) or bool(getattr(args, "send", False))
        mode = SupervisionMode.BATCH
        if getattr(args, "supervision_mode", None) == "per_mail":
            mode = SupervisionMode.PER_MAIL
        return cls(
            year=getattr(args, "year", None),
            month=getattr(args, "month", None),
            month_dir=getattr(args, "month_dir", None),
            excel_file=getattr(args, "excel_file", None),
            sheet=getattr(args, "sheet", None),
            strict=bool(getattr(args, "strict", False)),
            force_resend=bool(getattr(args, "force_resend", False)),
            fecha_limite_recepcion=getattr(args, "fecha_limite_recepcion", None),
            horario_recepcion=getattr(args, "horario_recepcion", None),
            fecha_limite_recordatorio=getattr(args, "fecha_limite_recordatorio", None),
            horario_recordatorio=getattr(args, "horario_recordatorio", None),
            allow_send=allow_send,
            supervision_mode=mode,
            streamlined=False,
            reminders_only=bool(getattr(args, "reminders_only", False)),
            only_emplids=list(getattr(args, "only_emplids", None) or []) or None,
        )

    @classmethod
    def from_api_params(cls, params: dict[str, Any]) -> "Stage1Context":
        from stages.streamlined import param_streamlined
        import maestro_contacto

        mode_raw = str(params.get("supervision_mode") or "batch")
        mode = (
            SupervisionMode.PER_MAIL
            if mode_raw == "per_mail"
            else SupervisionMode.BATCH
        )
        return cls(
            year=str(params.get("year")) if params.get("year") is not None else None,
            month=str(params.get("month") or ""),
            month_dir=(str(params["month_dir"]).strip() if params.get("month_dir") else None),
            excel_file=(str(params["excel_file"]).strip() if params.get("excel_file") else None),
            sheet=(str(params["sheet"]).strip() if params.get("sheet") else None),
            strict=bool(params.get("strict")),
            force_resend=bool(params.get("force_resend")),
            fecha_limite_recepcion=(
                " ".join(str(params["fecha_limite_recepcion"]).split())
                if params.get("fecha_limite_recepcion")
                else None
            ),
            horario_recepcion=(
                str(params["horario_recepcion"]).strip()
                if params.get("horario_recepcion")
                else None
            ),
            fecha_limite_recordatorio=(
                " ".join(str(params["fecha_limite_recordatorio"]).split())
                if params.get("fecha_limite_recordatorio")
                else None
            ),
            horario_recordatorio=(
                str(params["horario_recordatorio"]).strip()
                if params.get("horario_recordatorio")
                else None
            ),
            allow_send=bool(params.get("send")),
            supervision_mode=mode,
            supervised=True,
            streamlined=param_streamlined(params),
            reminders_only=bool(params.get("reminders_only")),
            only_emplids=maestro_contacto.parse_emplid_list(
                params.get("only_emplids") or params.get("only_rut")
            )
            or None,
        )


@dataclass
class Stage2Context:
    fecha_inicio: str | None = None
    fecha_fin: str | None = None
    dry_run: bool = False
    duplicate_policy: str | None = None
    streamlined: bool = False

    @classmethod
    def from_args(cls, args: Any) -> "Stage2Context":
        return cls(
            fecha_inicio=getattr(args, "fecha_inicio", None),
            fecha_fin=getattr(args, "fecha_fin", None),
            dry_run=bool(getattr(args, "dry_run", False)),
            duplicate_policy=None,
            streamlined=False,
        )

    @classmethod
    def from_api_params(cls, params: dict[str, Any]) -> "Stage2Context":
        from stages.streamlined import param_streamlined

        dup = params.get("duplicate_policy")
        return cls(
            fecha_inicio=str(params["fecha_inicio"]) if params.get("fecha_inicio") else None,
            fecha_fin=str(params["fecha_fin"]) if params.get("fecha_fin") else None,
            dry_run=bool(params.get("dry_run")),
            duplicate_policy=str(dup).upper()[:1] if dup else None,
            streamlined=param_streamlined(params),
        )


@dataclass
class Stage3Context:
    year: str | None = None
    month: str | None = None
    month_dir: str | None = None
    excel_file: str | None = None
    sheet: str | None = None
    strict: bool = False
    supervised: bool = False
    streamlined: bool = False

    @classmethod
    def from_args(cls, args: Any) -> "Stage3Context":
        return cls(
            year=getattr(args, "year", None),
            month=getattr(args, "month", None),
            month_dir=getattr(args, "month_dir", None),
            excel_file=getattr(args, "excel_file", None),
            sheet=getattr(args, "sheet", None),
            strict=bool(getattr(args, "strict", False)),
            supervised=False,
            streamlined=False,
        )

    @classmethod
    def from_api_params(cls, params: dict[str, Any]) -> "Stage3Context":
        from stages.streamlined import param_streamlined

        return cls(
            year=str(params.get("year")) if params.get("year") is not None else None,
            month=str(params.get("month") or ""),
            month_dir=(str(params["month_dir"]).strip() if params.get("month_dir") else None),
            excel_file=(str(params["excel_file"]).strip() if params.get("excel_file") else None),
            sheet=(str(params["sheet"]).strip() if params.get("sheet") else None),
            strict=bool(params.get("strict")),
            supervised=True,
            streamlined=param_streamlined(params),
        )


@dataclass
class Stage4Context:
    year: str | None = None
    month: str | None = None
    month_dir: str | None = None
    excel_file: str | None = None
    sheet: str | None = None
    strict: bool = False
    supervised: bool = False
    overwrite_ok: bool | None = None
    streamlined: bool = False

    @classmethod
    def from_args(cls, args: Any) -> "Stage4Context":
        return cls(
            year=getattr(args, "year", None),
            month=getattr(args, "month", None),
            month_dir=getattr(args, "month_dir", None),
            excel_file=getattr(args, "excel_file", None),
            sheet=getattr(args, "sheet", None),
            strict=bool(getattr(args, "strict", False)),
            supervised=False,
            overwrite_ok=None,
            streamlined=False,
        )

    @classmethod
    def from_api_params(cls, params: dict[str, Any]) -> "Stage4Context":
        from stages.streamlined import param_streamlined

        ow = params.get("overwrite_ok")
        return cls(
            year=str(params.get("year")) if params.get("year") is not None else None,
            month=str(params.get("month") or ""),
            month_dir=(str(params["month_dir"]).strip() if params.get("month_dir") else None),
            excel_file=(str(params["excel_file"]).strip() if params.get("excel_file") else None),
            sheet=(str(params["sheet"]).strip() if params.get("sheet") else None),
            strict=bool(params.get("strict")),
            supervised=True,
            overwrite_ok=bool(ow) if ow is not None else None,
            streamlined=param_streamlined(params),
        )


@dataclass
class Stage5Context:
    year: str | None = None
    month: str | None = None
    force_resend: bool = False
    allow_send: bool = False
    supervised: bool = False
    supervision_mode: SupervisionMode = SupervisionMode.PER_MAIL
    include_ok: bool = True
    include_error: bool = True
    include_reenvio: bool = True
    include_recordatorio: bool = True
    include_boleta_incorrecta: bool = True

    @classmethod
    def from_args(cls, args: Any) -> "Stage5Context":
        import utils

        allow_send = (not utils.is_non_interactive()) or bool(getattr(args, "send", False))
        mode_raw = getattr(args, "supervision_mode", None) or "batch"
        mode = (
            SupervisionMode.PER_MAIL
            if mode_raw == "per_mail"
            else SupervisionMode.BATCH
        )
        return cls(
            year=getattr(args, "year", None),
            month=getattr(args, "month", None),
            force_resend=bool(getattr(args, "force_resend", False)),
            allow_send=allow_send,
            supervision_mode=mode,
            include_ok=bool(getattr(args, "include_ok", True)),
            include_error=bool(getattr(args, "include_error", True)),
            include_reenvio=bool(getattr(args, "include_reenvio", True)),
            include_recordatorio=bool(getattr(args, "include_recordatorio", getattr(args, "include_reenvio", True))),
            include_boleta_incorrecta=bool(
                getattr(args, "include_boleta_incorrecta", getattr(args, "include_reenvio", True))
            ),
        )

    @classmethod
    def from_api_params(cls, params: dict[str, Any]) -> "Stage5Context":
        mode_raw = str(params.get("supervision_mode") or "batch")
        mode = (
            SupervisionMode.PER_MAIL
            if mode_raw == "per_mail"
            else SupervisionMode.BATCH
        )

        def _flag(name: str, default: bool = True) -> bool:
            if name not in params:
                return default
            return bool(params.get(name))

        reenvio_legacy = params.get("include_reenvio")
        reenvio_default = True if reenvio_legacy is None else bool(reenvio_legacy)

        return cls(
            year=str(params.get("year")) if params.get("year") is not None else None,
            month=str(params.get("month") or ""),
            force_resend=bool(params.get("force_resend")),
            allow_send=bool(params.get("send")),
            supervised=True,
            supervision_mode=mode,
            include_ok=_flag("include_ok", True),
            include_error=_flag("include_error", True),
            include_reenvio=_flag("include_reenvio", True),
            include_recordatorio=_flag("include_recordatorio", reenvio_default),
            include_boleta_incorrecta=_flag("include_boleta_incorrecta", reenvio_default),
        )


@dataclass
class Stage7Context:
    year: str | None = None
    month: str | None = None
    fecha_pago: str | None = None
    force_resend: bool = False
    allow_send: bool = False
    supervised: bool = False
    supervision_mode: SupervisionMode = SupervisionMode.PER_MAIL
    streamlined: bool = False

    @classmethod
    def from_args(cls, args: Any) -> "Stage7Context":
        import utils

        allow_send = (not utils.is_non_interactive()) or bool(getattr(args, "send", False))
        mode_raw = getattr(args, "supervision_mode", None) or "batch"
        mode = (
            SupervisionMode.PER_MAIL
            if mode_raw == "per_mail"
            else SupervisionMode.BATCH
        )
        return cls(
            year=getattr(args, "year", None),
            month=getattr(args, "month", None),
            fecha_pago=getattr(args, "fecha_pago", None),
            force_resend=bool(getattr(args, "force_resend", False)),
            allow_send=allow_send,
            supervision_mode=mode,
            streamlined=False,
        )

    @classmethod
    def from_api_params(cls, params: dict[str, Any]) -> "Stage7Context":
        from stages.streamlined import param_streamlined

        mode_raw = str(params.get("supervision_mode") or "batch")
        mode = (
            SupervisionMode.PER_MAIL
            if mode_raw == "per_mail"
            else SupervisionMode.BATCH
        )
        fp = params.get("fecha_pago")
        return cls(
            year=str(params.get("year")) if params.get("year") is not None else None,
            month=str(params.get("month") or ""),
            fecha_pago=str(fp).strip() if fp else None,
            force_resend=bool(params.get("force_resend")),
            allow_send=bool(params.get("send")),
            supervised=True,
            supervision_mode=mode,
            streamlined=param_streamlined(params),
        )


# --- Etapas 0, 6, 8, 9 y 10 ---------------------------------------------


def _texto_param(params: dict[str, Any], clave: str) -> str | None:
    valor = params.get(clave)
    return str(valor).strip() if valor not in (None, "") else None


@dataclass
class _PeriodoContext:
    """Campos comunes de las etapas que trabajan sobre la carpeta de un mes."""

    year: str | None = None
    month: str | None = None
    sheet: str | None = None
    supervised: bool = False
    streamlined: bool = False

    @classmethod
    def _base_args(cls, args: Any) -> dict[str, Any]:
        year = getattr(args, "year", None)
        return {
            "year": str(year) if year not in (None, "") else None,
            "month": getattr(args, "month", None),
            "sheet": getattr(args, "sheet", None),
            "supervised": False,
            "streamlined": False,
        }

    @classmethod
    def _base_api(cls, params: dict[str, Any]) -> dict[str, Any]:
        from stages.streamlined import param_streamlined

        return {
            "year": str(params["year"]) if params.get("year") is not None else None,
            "month": _texto_param(params, "month"),
            "sheet": _texto_param(params, "sheet"),
            "supervised": True,
            "streamlined": param_streamlined(params),
        }


@dataclass
class Stage0Context:
    year: str | None = None
    month: str | None = None
    ruta_maestro: str | None = None
    archivo_maestro: str | None = None
    ruta_bd: str | None = None
    ruta_salida: str | None = None
    csv_nuevos_docentes: str | None = None
    interactivo: bool = True
    """Sin usuario no se piden fichas ni se elige el maestro entre varios: se falla con un mensaje claro."""
    supervised: bool = False
    streamlined: bool = False
    archivos_api: dict[str, str | None] = field(default_factory=dict)

    @classmethod
    def from_args(cls, args: Any) -> "Stage0Context":
        import utils

        año = getattr(args, "año", None)
        return cls(
            year=str(año) if año is not None else None,
            month=getattr(args, "mes", None),
            ruta_maestro=getattr(args, "ruta_maestro", None),
            archivo_maestro=getattr(args, "archivo_maestro", None),
            ruta_bd=getattr(args, "ruta_bd", None),
            ruta_salida=getattr(args, "ruta_salida", None),
            csv_nuevos_docentes=getattr(args, "csv_nuevos_docentes", None),
            interactivo=not utils.is_non_interactive(),
        )

    @classmethod
    def from_api_params(cls, params: dict[str, Any]) -> "Stage0Context":
        from stages.streamlined import param_streamlined

        return cls(
            year=str(params["year"]) if params.get("year") is not None else None,
            month=_texto_param(params, "month"),
            interactivo=True,
            supervised=True,
            streamlined=param_streamlined(params),
            archivos_api={k: _texto_param(params, k) for k in ("maestro_file", "bd_file", "output_file")},
        )

    def resolver_archivos_api(self) -> None:
        """Rutas confinadas del maestro, la BD y la salida pedidas por la API (ValueError si no son válidas)."""
        if not self.year or not self.month or not any(self.archivos_api.values()):
            return
        import stage_commands

        rutas = stage_commands.rutas_paso0(self.year, self.month, **self.archivos_api)
        self.ruta_maestro = rutas["maestro"] or self.ruta_maestro
        self.ruta_bd = rutas["bd"] or self.ruta_bd
        self.ruta_salida = rutas["salida"] or self.ruta_salida


@dataclass
class Stage6Context(_PeriodoContext):
    publicar: bool = False
    """Al terminar: aviso report.ready, rastro en logs_informe, reinicio de Contabilidad y snapshot (web)."""

    @classmethod
    def from_args(cls, args: Any) -> "Stage6Context":
        return cls(**cls._base_args(args))

    @classmethod
    def from_api_params(cls, params: dict[str, Any]) -> "Stage6Context":
        return cls(**cls._base_api(params), publicar=True)


def ruta_en_raiz(rel: str | None) -> str | None:
    """Las rutas relativas que llegan por la API cuelgan de BH_RAIZ."""
    if not rel:
        return None
    import os

    import config

    rel = rel.replace("/", os.sep)
    return rel if os.path.isabs(rel) else os.path.join(config.RAIZ, rel)


@dataclass
class Stage8Context(_PeriodoContext):
    mover: bool = False
    dry_run: bool = False
    no_interactive: bool = False
    map_csv: str | None = None

    @classmethod
    def from_args(cls, args: Any) -> "Stage8Context":
        return cls(
            **cls._base_args(args),
            mover=bool(getattr(args, "mover", False)),
            dry_run=bool(getattr(args, "dry_run", False)),
            no_interactive=bool(getattr(args, "no_interactive", False)),
            map_csv=getattr(args, "map", None),
        )

    @classmethod
    def from_api_params(cls, params: dict[str, Any]) -> "Stage8Context":
        return cls(
            **cls._base_api(params),
            mover=bool(params.get("mover")),
            dry_run=bool(params.get("dry_run")),
            no_interactive=bool(params.get("no_interactive")),
            map_csv=ruta_en_raiz(_texto_param(params, "map_csv")),
        )


@dataclass
class Stage9Context(_PeriodoContext):
    agrupar_archivos: bool = False

    @classmethod
    def from_args(cls, args: Any) -> "Stage9Context":
        return cls(**cls._base_args(args), agrupar_archivos=bool(getattr(args, "agrupar_archivos", False)))

    @classmethod
    def from_api_params(cls, params: dict[str, Any]) -> "Stage9Context":
        return cls(**cls._base_api(params), agrupar_archivos=bool(params.get("agrupar_archivos")))


def _procesos_por_defecto() -> int:
    from multiprocessing import cpu_count

    return max(1, cpu_count() - 1)


@dataclass
class Stage10Context(_PeriodoContext):
    institucion: str | None = None
    dry_run: bool = False
    force: bool = False
    mark: bool = True
    ocr: bool = False
    rename: bool = False
    processes: int = field(default_factory=_procesos_por_defecto)

    @classmethod
    def from_args(cls, args: Any) -> "Stage10Context":
        return cls(
            **cls._base_args(args),
            institucion=getattr(args, "institucion", None),
            dry_run=bool(getattr(args, "dry_run", False)),
            force=bool(getattr(args, "force", False)),
            mark=bool(getattr(args, "mark", True)),
            ocr=bool(getattr(args, "ocr", False)),
            rename=bool(getattr(args, "rename", False)),
            processes=int(getattr(args, "processes", None) or _procesos_por_defecto()),
        )

    @classmethod
    def from_api_params(cls, params: dict[str, Any]) -> "Stage10Context":
        return cls(
            **cls._base_api(params),
            institucion=_texto_param(params, "institucion"),
            dry_run=bool(params.get("dry_run")),
            force=bool(params.get("force")),
        )
