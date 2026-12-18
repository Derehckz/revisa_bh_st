"""App FastAPI: middleware, manejo de errores, arranque y montaje de routers y SPA."""
from __future__ import annotations

import os
import sys

_repo = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
for _p in (os.path.join(_repo, "lib"), _repo):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import json
import logging
import time
import uuid
from contextlib import asynccontextmanager
from datetime import UTC, datetime

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

import read_precedence
from api import schemas, security, services
from api.errors import ErrorDeDominio
from api.interactive.router import router as interactive_router
from api.routers import admin, audit, boletas, docentes, jobs, operations, periods
from api.spa import is_api_or_docs_path, mount_frontend_spa
from settings import get_setting


def _al_arrancar(app: FastAPI) -> None:
    app.state.started_at = datetime.now(UTC).isoformat()
    try:
        from db import pipeline_repository

        cerradas = pipeline_repository.cerrar_corridas_colgadas()
        if cerradas:
            logging.getLogger(__name__).info("Se cerraron %s corrida(s) que quedaron en curso.", cerradas)
    except Exception:
        logging.getLogger(__name__).exception("No se pudieron cerrar las corridas en curso al arrancar.")
    try:
        services.sincronizar_periodos_desde_disco()
    except Exception:
        logging.getLogger(__name__).exception("No se pudieron registrar los períodos de la carpeta al arrancar.")


@asynccontextmanager
async def _lifespan(app: FastAPI):
    _al_arrancar(app)
    yield


app = FastAPI(
    title="Boletas Honorarios",
    version="0.2.0",
    description="API + interfaz web de Boletas Honorarios.",
    lifespan=_lifespan,
)

security.install_cors(app)
logger = logging.getLogger("boletas.api")
_ACCESS_LOGGER = logging.getLogger("boletas.api.access")


class _AccessJsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "message": record.getMessage(),
            "request_id": getattr(record, "request_id", None),
            "method": getattr(record, "method", None),
            "path": getattr(record, "path", None),
            "status_code": getattr(record, "status_code", None),
            "duration_ms": getattr(record, "duration_ms", None),
            "client_ip": getattr(record, "client_ip", None),
        }
        return json.dumps(payload, ensure_ascii=False)


def _configure_access_logger() -> None:
    if _ACCESS_LOGGER.handlers:
        return
    raiz = get_setting("BH_RAIZ", os.getcwd())
    log_path = get_setting("BH_API_ACCESS_LOG_PATH", "").strip()
    if not log_path:
        log_path = os.path.join(raiz, ".logs", "api_access.jsonl")
    os.makedirs(os.path.dirname(log_path), exist_ok=True)
    handler = logging.FileHandler(log_path, encoding="utf-8")
    handler.setFormatter(_AccessJsonFormatter())
    _ACCESS_LOGGER.setLevel(logging.INFO)
    _ACCESS_LOGGER.propagate = False
    _ACCESS_LOGGER.addHandler(handler)


_configure_access_logger()


def _build_error_payload(
    code: str, message: str, details: dict | list | None = None, request_id: str | None = None
) -> dict:
    payload_details = details if details is not None else {}
    if isinstance(payload_details, dict) and request_id:
        payload_details = {**payload_details, "request_id": request_id}
    return {"code": code, "message": message, "details": payload_details}


@app.middleware("http")
async def request_context_middleware(request: Request, call_next):
    request_id = request.headers.get("x-request-id", "").strip() or uuid.uuid4().hex
    request.state.request_id = request_id
    request.state.client_ip = request.client.host if request.client else "unknown"
    started = time.perf_counter()

    if request.url.path != "/health" and is_api_or_docs_path(request.url.path):
        rate = security.check_rate_limit(
            client_ip=request.state.client_ip,
            api_key=request.headers.get("x-api-key"),
        )
        if rate.get("limited"):
            payload = _build_error_payload(
                "RATE_LIMIT_EXCEEDED",
                "Demasiadas solicitudes. Intente nuevamente mas tarde.",
                {
                    "limit": rate.get("limit"),
                    "window_seconds": rate.get("window_seconds"),
                    "retry_after_seconds": rate.get("retry_after"),
                },
                request_id=request_id,
            )
            response = JSONResponse(status_code=429, content=payload)
            response.headers["x-request-id"] = request_id
            response.headers["retry-after"] = str(rate.get("retry_after", 1))
            return response

    try:
        response = await call_next(request)
    except Exception:
        logger.exception(
            "api.unhandled_exception",
            extra={"request_id": request_id, "method": request.method, "path": request.url.path},
        )
        raise

    elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
    response.headers["x-request-id"] = request_id
    logger.info(
        "api.request",
        extra={
            "request_id": request_id,
            "method": request.method,
            "path": request.url.path,
            "status_code": response.status_code,
            "duration_ms": elapsed_ms,
        },
    )
    _ACCESS_LOGGER.info(
        "api.access",
        extra={
            "request_id": request_id,
            "method": request.method,
            "path": request.url.path,
            "status_code": response.status_code,
            "duration_ms": elapsed_ms,
            "client_ip": request.state.client_ip,
        },
    )
    return response


@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException):
    request_id = getattr(request.state, "request_id", None)
    detail = exc.detail
    if isinstance(detail, dict) and {"code", "message", "details"}.issubset(detail.keys()):
        if isinstance(detail.get("details"), dict) and request_id:
            detail = {**detail, "details": {**detail["details"], "request_id": request_id}}
        return JSONResponse(status_code=exc.status_code, content=detail)
    return JSONResponse(
        status_code=exc.status_code,
        content=_build_error_payload("HTTP_ERROR", str(detail), {}, request_id=request_id),
    )


@app.exception_handler(ErrorDeDominio)
async def domain_error_handler(request: Request, exc: ErrorDeDominio):
    return await http_exception_handler(request, HTTPException(status_code=exc.status_code, detail=exc.detail))


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    request_id = getattr(request.state, "request_id", None)
    errs = exc.errors()
    # Mensaje corto legible (el detalle completo va en details.errors).
    parts: list[str] = []
    for err in errs[:3]:
        loc = ".".join(str(x) for x in err.get("loc", ()) if x not in ("body", "query", "path"))
        msg = str(err.get("msg") or "inválido")
        parts.append(f"{loc}: {msg}" if loc else msg)
    summary = "; ".join(parts) if parts else "Parámetros de entrada inválidos"
    return JSONResponse(
        status_code=422,
        content=_build_error_payload(
            "VALIDATION_ERROR",
            summary,
            {"errors": errs},
            request_id=request_id,
        ),
    )


@app.get("/health", response_model=schemas.HealthResponse)
def health() -> dict:
    from api.spa import frontend_dist_ready
    import app_capabilities

    return {
        "status": "ok",
        "ui": "embedded" if frontend_dist_ready() else "api_only",
        "capabilities_version": app_capabilities.CAPABILITIES_VERSION,
        "capabilities": dict(app_capabilities.CAPABILITIES),
        "read_from_db": read_precedence.bd_manda(),
        "started_at": getattr(app.state, "started_at", None),
    }


app.include_router(interactive_router)
for _router in (periods, boletas, docentes, operations, jobs, admin, audit):
    app.include_router(_router.router)

# SPA al final: no debe tapar rutas API registradas arriba.
_SPA_MOUNTED = mount_frontend_spa(app)
