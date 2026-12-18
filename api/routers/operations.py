"""Operación del período: avance, informes, cierre, preparación del mes y arranque de etapas."""
from __future__ import annotations

import os
from typing import Annotated

from fastapi import APIRouter, Body, File, Form, HTTPException, Path, Query, UploadFile
from fastapi.responses import FileResponse, StreamingResponse

from api import operations, schemas
from api.routers._comun import CON_API_KEY, MEDIA_XLSX, Month, Operator, Year, audit_safe, errores_http

router = APIRouter(prefix="/operations", dependencies=CON_API_KEY)

StageNum = Annotated[int, Path(ge=0, le=10)]
FormYear = Annotated[int, Form(ge=2000, le=2100)]
FormMonth = Annotated[str, Form(min_length=3, max_length=20)]

_ERRORES_JOB = (
    (operations.StageNotEnabledError, 501),
    (operations.PeriodLockError, 409),
    (FileNotFoundError, 422),
    (ValueError, 422),
)


@router.get("/stages")
def operations_stages_list() -> dict:
    return operations.list_stages()


@router.get("/period/overview")
def operations_period_overview(year: Year, month: Month) -> dict:
    return operations.period_overview(year, month)


@router.get("/period/excel-avance")
def operations_period_excel_avance(
    year: Year, month: Month, row_limit: int = Query(500, ge=0, le=2000)
) -> dict:
    return operations.excel_avance(year, month, row_limit=row_limit)


@router.get("/period/final-report")
def operations_period_final_report(year: Year, month: Month) -> dict:
    return operations.final_report(year, month)


@router.get("/period/pagos-report")
def operations_period_pagos_report(year: Year, month: Month) -> dict:
    return operations.pagos_report(year, month)


@router.get("/period/monthly-checklist")
def operations_period_monthly_checklist(year: Year, month: Month) -> dict:
    return operations.monthly_checklist(year, month)


@router.post("/period/close")
def operations_period_close(operator: Operator, body: schemas.PeriodCloseRequest = Body(...)) -> dict:
    with errores_http((ValueError, 422)):
        return operations.close_period(
            body.year, body.month.strip(), operator=operator or body.operator, force=body.force
        )


@router.post("/period/reopen")
def operations_period_reopen(operator: Operator, body: schemas.PeriodReopenRequest = Body(...)) -> dict:
    with errores_http((ValueError, 422)):
        return operations.reopen_period(body.year, body.month.strip(), operator=operator or body.operator)


@router.post("/period/contabilidad-validate")
def operations_period_contabilidad_validate(
    operator: Operator, body: schemas.ContabilidadValidateRequest = Body(...)
) -> dict:
    """Marca validación de Contabilidad sobre el informe (ok | con_observaciones | pendiente)."""
    with errores_http((ValueError, 422)):
        return operations.mark_contabilidad(
            body.year,
            body.month.strip(),
            status=body.status.strip(),
            operator=operator or body.operator,
            notes=body.notes,
        )


@router.get("/period/inbox-gaps", deprecated=True)
def operations_period_inbox_gaps(
    year: Year,
    month: Month,
    fecha_inicio: str | None = Query(default=None, description="dd/mm/yyyy opcional"),
    fecha_fin: str | None = Query(default=None, description="dd/mm/yyyy opcional"),
) -> dict:
    """Detecta boletas bhe_ en Inbox para filas NO RECIBIDO que aún no están en carpeta."""
    with errores_http((ValueError, 422), (RuntimeError, 503)):
        return operations.inbox_gaps_scan(year, month, fecha_inicio=fecha_inicio, fecha_fin=fecha_fin)


@router.get("/period/validate-maestro", deprecated=True)
def operations_validate_maestro(
    year: Year, month: Month, filename: str | None = Query(default=None)
) -> dict:
    path = operations.default_maestro_path(year, month, filename)
    if not path:
        raise HTTPException(status_code=404, detail="No hay maestro en la carpeta del mes.")
    return operations.validate_maestro_file(path)


@router.get("/periods/missing")
def operations_periods_missing(year: Year) -> dict:
    """Meses del año que aún no tienen carpeta en disco."""
    import period_bootstrap

    try:
        return period_bootstrap.list_missing_months(year)
    except period_bootstrap.PeriodBootstrapError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.post("/periods")
def operations_create_period(body: schemas.CreatePeriodRequest = Body(...)) -> dict:
    """Crea carpeta RAIZ/{año}/{Mes} y registra el período abierto en BD."""
    import period_bootstrap

    try:
        return period_bootstrap.create_period(body.year, body.month_name)
    except period_bootstrap.PeriodBootstrapError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.get("/period/setup")
def operations_period_setup(year: Year, month: Month) -> dict:
    """Checklist de preparación del mes (maestro, BD, PDF, Outlook)."""
    import period_bootstrap

    try:
        return period_bootstrap.period_setup(year, month)
    except period_bootstrap.PeriodBootstrapError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.post("/period/upload")
async def operations_period_upload(
    year: FormYear,
    month: FormMonth,
    kind: str = Form(...),
    file: UploadFile = File(...),
) -> dict:
    """Sube maestro, BD-DOCENTES, PDF de ejemplo o Excel de pagos Contabilidad (kind=pagos)."""
    import period_bootstrap

    data = await file.read()
    try:
        return period_bootstrap.upload_period_file(
            year, month, kind, filename=file.filename or "upload.bin", data=data
        )
    except period_bootstrap.PeriodBootstrapError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.post("/stages/7/import-pagos")
async def operations_stage7_import_pagos(
    year: FormYear,
    month: FormMonth,
    paste: str | None = Form(None),
    file: UploadFile | None = File(None),
) -> dict:
    """Importa tabla Contabilidad (pegar HTML/TSV/CSV o subir archivo) → hoja Pagos + MAIL/SEDE."""
    import pagos_import
    import period_bootstrap

    paste_txt = (paste or "").strip()
    file_bytes = await file.read() if file is not None else b""
    filename = (file.filename if file is not None else "") or ""

    if not paste_txt and not file_bytes:
        raise HTTPException(
            status_code=422,
            detail="Pegá la tabla del correo de Contabilidad o subí un .csv/.xlsx.",
        )

    try:
        if file_bytes:
            # Reutiliza bootstrap: guarda y escribe Pagos
            return period_bootstrap.upload_period_file(
                year, month, "pagos", filename=filename or "Contabilidad_Pagos.csv", data=file_bytes
            )
        return pagos_import.import_pagos_from_paste(year=year, month=month, paste=paste_txt, write=True)
    except period_bootstrap.PeriodBootstrapError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"No se pudo importar pagos: {exc}") from exc


@router.post("/stages/7/preview-pagos")
def operations_stage7_preview_pagos(body: schemas.PagosPreviewRequest = Body(...)) -> dict:
    """Previsualiza correos de pago desde la hoja Pagos (sin enviar)."""
    import pagos_import

    with errores_http(
        (FileNotFoundError, 404), (ValueError, 422), fallback=(400, "No se pudo previsualizar")
    ):
        return pagos_import.preview_pagos_emails(
            year=body.year,
            month=body.month,
            fecha_pago=body.fecha_pago,
            force_resend=body.force_resend,
        )


@router.post("/local/open")
def operations_local_open(body: schemas.LocalOpenRequest = Body(...)) -> dict:
    """Abre Solicitud.xlsx (u otro archivo) o la carpeta del mes en este equipo."""
    import local_open

    with errores_http((FileNotFoundError, 404), (ValueError, 422), (RuntimeError, 503)):
        target = (body.target or "file").strip().lower()
        if target == "folder":
            return local_open.open_local_folder(local_open.resolve_period_dir(body.year, body.month))
        if body.stage_num is not None:
            return local_open.open_stage_primary(body.year, body.month, body.stage_num)
        name = (body.filename or "Solicitud.xlsx").strip() or "Solicitud.xlsx"
        return local_open.open_local_file(local_open.resolve_period_file(body.year, body.month, name=name))


@router.get("/period/file")
def operations_period_file(
    year: Year,
    month: Month,
    filename: str = Query("Solicitud.xlsx", min_length=1, max_length=200),
):
    """Descarga un archivo del mes (p. ej. Solicitud.xlsx con el informe)."""
    import local_open

    with errores_http((FileNotFoundError, 404), (ValueError, 422)):
        path = local_open.resolve_period_file(year, month, name=filename)
    return FileResponse(path, filename=os.path.basename(path))


@router.get("/period/export-db")
def operations_period_export_db(year: Year, month: Month, operator: Operator):
    """Exporta snapshot Excel del período generado desde PostgreSQL."""
    with errores_http((ValueError, 422)):
        filename, content = operations.export_period_snapshot_excel(year, month)
    audit_safe(
        "period.export_solicitud",
        operator=operator,
        period_year=year,
        period_month=month,
        entity="solicitud",
        detail={"filename": filename},
    )
    return StreamingResponse(
        iter([content]),
        media_type=MEDIA_XLSX,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/period/sync-status", deprecated=True)
def operations_period_sync_status(
    year: Year, month: Month, refresh: bool = Query(default=False)
) -> dict:
    return operations.period_sync_status(year, month, refresh=refresh)


@router.get("/stages/{stage_num}/options")
def operations_stage_options(stage_num: StageNum, year: Year, month: Month) -> dict:
    with errores_http((ValueError, 422)):
        return operations.list_stage_options(stage_num, year, month)


@router.post("/stages/{stage_num}/start")
def operations_stage_start(
    stage_num: StageNum, operator: Operator, body: schemas.StageStartRequest = Body(...)
) -> dict:
    payload = body.model_dump(exclude_none=True)
    if operator:
        payload["operator"] = operator
    with errores_http(*_ERRORES_JOB):
        return operations.start_stage_job(stage_num, payload)


@router.get("/step0/options")
def step0_options(year: Year, month: Month) -> dict:
    return operations.list_stage_options(0, year, month)


@router.get("/step0/arrastre-preview")
def step0_arrastre_preview(year: Year, month: Month) -> dict:
    with errores_http((ValueError, 422)):
        return operations.preview_step0_arrastre(year, month)


@router.post("/step0/start")
def step0_start(
    year: Year,
    month: Month,
    maestro_file: str = Query(..., min_length=5, max_length=255),
    bd_file: str = Query(..., min_length=5, max_length=255),
    output_file: str | None = Query(default=None, min_length=5, max_length=255),
) -> dict:
    with errores_http(*_ERRORES_JOB):
        return operations.start_step0_job(
            year=year, month=month, maestro_file=maestro_file, bd_file=bd_file, output_file=output_file
        )
