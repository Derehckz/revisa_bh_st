"""Almacén de sesiones interactivas en memoria + disco."""
from __future__ import annotations

import json
import logging
import os
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from typing import Any

from settings import get_setting
from period_lock import PeriodLock, PeriodLockError

_REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
_EXECUTOR = ThreadPoolExecutor(max_workers=2, thread_name_prefix="bh-interactive")
_LOCK = threading.Lock()
_SESSIONS: dict[str, dict[str, Any]] = {}


def _state_root() -> str:
    return os.path.abspath(get_setting("BH_RAIZ", _REPO_ROOT))


def sessions_dir() -> str:
    path = os.path.join(_state_root(), ".state", "interactive-sessions")
    os.makedirs(path, exist_ok=True)
    return path


def _session_dir(session_id: str) -> str:
    path = os.path.join(sessions_dir(), session_id)
    os.makedirs(path, exist_ok=True)
    return path


def _meta_path(session_id: str) -> str:
    return os.path.join(_session_dir(session_id), "meta.json")


def _events_path(session_id: str) -> str:
    return os.path.join(_session_dir(session_id), "events.jsonl")


def _persist_meta(session: dict[str, Any]) -> None:
    with open(_meta_path(session["id"]), "w", encoding="utf-8") as f:
        json.dump(session, f, ensure_ascii=False, indent=2)


def create_session(stage_num: int, params: dict[str, Any]) -> dict[str, Any]:
    import stage_commands

    stage_commands.validate_interactive_params(stage_num, params)
    year = params.get("year")
    month = params.get("month")
    if year is None or not month:
        raise ValueError("params debe incluir year y month")

    session_id = uuid.uuid4().hex[:12]
    from interaction.session_bus import SessionBus

    bus = SessionBus(session_id)

    period_lock = PeriodLock(year, month, script=f"interactive-{stage_num}")
    try:
        period_lock.acquire()
    except PeriodLockError as exc:
        raise ValueError(
            f"No se puede iniciar la sesión: período {month} {year} está bloqueado "
            f"por otra ejecución en curso ({exc})"
        ) from exc

    session = {
        "id": session_id,
        "stage_num": stage_num,
        "year": year,
        "month": month,
        "params": dict(params),
        "status": "created",
        "created_at": datetime.now(UTC).isoformat(),
        "finished_at": None,
        "result": None,
        "bus": bus,
        "lock": period_lock,
    }
    with _LOCK:
        for s in _SESSIONS.values():
            if (
                s.get("status") in ("running", "waiting_input", "created")
                and s.get("year") == year
                and s.get("month") == month
                and s.get("stage_num") == stage_num
            ):
                period_lock.release()
                raise ValueError(
                    f"Ya hay sesión activa para paso {stage_num} en {month} {year} "
                    f"(id={s['id']})"
                )
        _SESSIONS[session_id] = session
    if stage_num == 1:
        try:
            import period_mail_config

            period_mail_config.save_deadlines(year, month, params)
        except Exception as exc:
            logging.warning("No se guardaron plazos del período al crear sesión: %s", exc)
    _persist_meta(_public_meta(session))
    return _public_meta(session)


def _public_meta(session: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": session["id"],
        "stage_num": session["stage_num"],
        "year": session["year"],
        "month": session["month"],
        "params": session.get("params") or {},
        "status": session.get("status", "created"),
        "created_at": session.get("created_at"),
        "finished_at": session.get("finished_at"),
        "result": session.get("result"),
    }


def _normalize_event(raw: dict[str, Any], seq: int) -> dict[str, Any]:
    """El JSONL guarda log/tabla en la raíz; la UI espera esos campos en payload."""
    payload = raw.get("payload") if isinstance(raw.get("payload"), dict) else {}
    merged = dict(payload)
    for key, value in raw.items():
        if key in {"type", "ts", "seq", "v", "session_id", "payload"}:
            continue
        merged.setdefault(key, value)
    return {
        "v": raw.get("v", 1),
        "session_id": raw.get("session_id") or "",
        "seq": int(raw.get("seq") or seq),
        "ts": raw.get("ts"),
        "type": raw.get("type"),
        "payload": merged,
    }


def load_events(session_id: str) -> list[dict[str, Any]]:
    path = os.path.join(sessions_dir(), session_id, "events.jsonl")
    if not os.path.isfile(path):
        return []
    events: list[dict[str, Any]] = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                raw = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(raw, dict):
                events.append(_normalize_event(raw, len(events) + 1))
    return events[-500:]


def latest_session(stage_num: int, year: int | str, month: str) -> dict[str, Any] | None:
    """Última sesión guardada del paso para ese período."""
    root = sessions_dir()
    best: dict[str, Any] | None = None
    best_key = ""
    try:
        names = os.listdir(root)
    except OSError:
        return None
    for name in names:
        meta_path = os.path.join(root, name, "meta.json")
        if not os.path.isfile(meta_path):
            continue
        try:
            with open(meta_path, encoding="utf-8") as f:
                meta = json.load(f)
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(meta, dict):
            continue
        if int(meta.get("stage_num", -1)) != int(stage_num):
            continue
        if str(meta.get("year")) != str(year) or str(meta.get("month")) != str(month):
            continue
        key = str(meta.get("finished_at") or meta.get("created_at") or "")
        if best is None or key >= best_key:
            best = meta
            best_key = key
    return best


def get_session(session_id: str) -> dict[str, Any] | None:
    with _LOCK:
        s = _SESSIONS.get(session_id)
    if s:
        return _public_meta(s)
    meta_path = _meta_path(session_id)
    if not os.path.isfile(meta_path):
        return None
    with open(meta_path, encoding="utf-8") as f:
        return json.load(f)


def get_live_session(session_id: str) -> dict[str, Any]:
    with _LOCK:
        s = _SESSIONS.get(session_id)
    if not s:
        raise KeyError(session_id)
    return s


def fail_orphan_session(session_id: str, message: str) -> None:
    """Marca en disco una sesión cuyo proceso ya no existe (p. ej. tras reiniciar la API)."""
    meta = get_session(session_id)
    if not meta or meta.get("status") in ("completed", "cancelled", "failed"):
        return
    meta["status"] = "failed"
    meta["finished_at"] = datetime.now(UTC).isoformat()
    meta["result"] = {"ok": False, "error": message}
    path = _meta_path(session_id)
    if not os.path.isfile(path):
        return
    with open(path, "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)


def get_session_bus(session_id: str) -> Any:
    with _LOCK:
        s = _SESSIONS.get(session_id)
    if not s:
        raise KeyError(session_id)
    return s["bus"]


def update_session_status(session_id: str, status: str, **extra: Any) -> None:
    with _LOCK:
        s = _SESSIONS.get(session_id)
        if not s:
            return
        s["status"] = status
        for k, v in extra.items():
            s[k] = v
        if status in ("completed", "cancelled", "failed"):
            s["finished_at"] = datetime.now(UTC).isoformat()
            _release_session_lock(s)
        _persist_meta(_public_meta(s))


def _release_session_lock(session: dict[str, Any]) -> None:
    lock = session.get("lock")
    if lock is None:
        return
    try:
        lock.release()
    except Exception:
        pass


def release_session_lock_if_held(session_id: str) -> None:
    """Libera el PeriodLock de la sesión si sigue retenido (usado en runner.finally)."""
    with _LOCK:
        s = _SESSIONS.get(session_id)
    if s:
        _release_session_lock(s)


def submit_executor(fn) -> None:
    _EXECUTOR.submit(fn)


def cancel_session(session_id: str) -> dict[str, Any]:
    with _LOCK:
        s = _SESSIONS.get(session_id)
    if not s:
        raise KeyError(session_id)
    bus = s["bus"]
    bus.cancel()
    try:
        update_session_status(session_id, "cancelled")
    finally:
        _release_session_lock(s)
    return _public_meta(s)
