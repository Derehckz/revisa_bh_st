"""Controles de seguridad y configuracion HTTP para API."""
from __future__ import annotations

import hmac
import re
import threading
import time
from collections import defaultdict, deque

from fastapi import Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from settings import get_setting


def get_cors_origins() -> list[str]:
    raw = get_setting("BH_API_CORS_ORIGINS", "").strip()
    if not raw:
        return []
    return [item.strip() for item in raw.split(",") if item.strip()]


def install_cors(app) -> None:
    origins = get_cors_origins()
    if not origins:
        return
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["*"],
    )


def require_api_key(x_api_key: str | None = Header(default=None)) -> None:
    valid_keys = get_api_keys()
    if not valid_keys:
        raise HTTPException(
            status_code=503,
            detail={
                "code": "SECURITY_NOT_CONFIGURED",
                "message": "API key no configurada en servidor",
                "details": {"required_env": "BH_API_KEY o BH_API_KEYS"},
            },
        )
    if not x_api_key or not _key_valida(x_api_key, valid_keys):
        raise HTTPException(
            status_code=401,
            detail={
                "code": "UNAUTHORIZED",
                "message": "x-api-key invalida o ausente",
                "details": {},
            },
        )


ID_PATTERN = r"^[a-f0-9]{12}$"
_ID_RE = re.compile(ID_PATTERN)


def is_valid_id(value: str | None) -> bool:
    """job_id y session_id: uuid4().hex[:12]."""
    return bool(value) and bool(_ID_RE.fullmatch(value))


def key_valida(candidata: str | None, valid_keys: set[str] | None = None) -> bool:
    keys = get_api_keys() if valid_keys is None else valid_keys
    return bool(candidata) and _key_valida(candidata, keys)


def _key_valida(candidata: str, valid_keys: set[str]) -> bool:
    recibida = candidata.encode("utf-8")
    ok = False
    for key in valid_keys:
        ok |= hmac.compare_digest(recibida, key.encode("utf-8"))
    return ok


def get_operator_name(x_operator_name: str | None = Header(default=None)) -> str | None:
    """Nombre del operador enviado por la UI (auditoría suave)."""
    name = (x_operator_name or "").strip()
    return name[:128] if name else None


def get_api_keys() -> set[str]:
    keys: set[str] = set()
    primary = get_setting("BH_API_KEY", "").strip()
    if primary:
        keys.add(primary)

    previous = get_setting("BH_API_KEY_PREVIOUS", "").strip()
    if previous:
        keys.add(previous)

    multi = get_setting("BH_API_KEYS", "").strip()
    if multi:
        keys.update(item.strip() for item in multi.split(",") if item.strip())

    return keys


_RATE_BUCKETS: dict[str, deque[float]] = defaultdict(deque)
_RATE_LOCK = threading.Lock()


def _get_rate_config() -> tuple[int, int]:
    try:
        max_requests = int(get_setting("BH_API_RATE_LIMIT_MAX_REQUESTS", "120"))
    except ValueError:
        max_requests = 120
    try:
        window_seconds = int(get_setting("BH_API_RATE_LIMIT_WINDOW_SECONDS", "60"))
    except ValueError:
        window_seconds = 60
    return max(1, max_requests), max(1, window_seconds)


def _is_rate_limit_enabled() -> bool:
    raw = get_setting("BH_API_RATE_LIMIT_ENABLED", "1").strip().lower()
    return raw in {"1", "true", "yes", "y", "si", "s"}


_PRUNE_THRESHOLD = 256


def _prune_buckets(window_start: float) -> None:
    for key in [k for k, b in _RATE_BUCKETS.items() if not b or b[-1] < window_start]:
        del _RATE_BUCKETS[key]


def check_rate_limit(client_ip: str, api_key: str | None = None) -> dict:
    """Límite por IP: la key no entra en el bucket, así rotar keys inválidas no lo evade."""
    if not _is_rate_limit_enabled():
        return {"limited": False}

    max_requests, window_seconds = _get_rate_config()
    bucket_key = client_ip or "unknown"
    now = time.monotonic()
    window_start = now - window_seconds

    with _RATE_LOCK:
        if len(_RATE_BUCKETS) > _PRUNE_THRESHOLD:
            _prune_buckets(window_start)
        bucket = _RATE_BUCKETS[bucket_key]
        while bucket and bucket[0] < window_start:
            bucket.popleft()
        if len(bucket) >= max_requests:
            retry_after = max(1, int(window_seconds - (now - bucket[0])))
            return {
                "limited": True,
                "retry_after": retry_after,
                "limit": max_requests,
                "window_seconds": window_seconds,
            }
        bucket.append(now)

    return {"limited": False, "limit": max_requests, "window_seconds": window_seconds}
