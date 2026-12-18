"""Registro de jobs por subprocess: memoria del proceso + ``.state/ops-jobs/<id>.json``."""
from __future__ import annotations

import json
import os
import re
import threading
from datetime import UTC, datetime

from api.state import state_dir
from period_lock import PeriodLock

_JOBS: dict[str, dict] = {}
_JOBS_LOCK = threading.Lock()
_LOADED = False
# Locks de período por job_id (no persistidos; viven mientras el proceso API esté arriba).
_JOB_LOCKS: dict[str, PeriodLock] = {}
_JOB_LOCKS_LOCK = threading.Lock()
_JOB_ID_RE = re.compile(r"[a-f0-9]{12}")


def jobs_dir() -> str:
    return state_dir("ops-jobs")


def _job_meta_path(job_id: str) -> str:
    if not _JOB_ID_RE.fullmatch(str(job_id or "")):
        raise KeyError(job_id)
    return os.path.join(jobs_dir(), f"{job_id}.json")


def _pid_alive(pid: int) -> bool:
    if os.name == "nt":
        try:
            import ctypes

            kernel = ctypes.windll.kernel32
            handle = kernel.OpenProcess(0x1000, False, int(pid))
            if handle:
                kernel.CloseHandle(handle)
                return True
            return False
        except Exception:
            return False
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def persist(job: dict) -> None:
    with open(_job_meta_path(job["id"]), "w", encoding="utf-8") as f:
        json.dump(job, f, ensure_ascii=False, indent=2)


def ensure_loaded() -> None:
    """Carga los jobs del disco una vez; los que quedaron "running" sin proceso vivo pasan a "failed"."""
    global _LOADED
    if _LOADED:
        return
    carpeta = jobs_dir()
    for name in os.listdir(carpeta):
        if not name.endswith(".json"):
            continue
        try:
            with open(os.path.join(carpeta, name), encoding="utf-8") as f:
                job = json.load(f)
            if job.get("status") == "running" and not (job.get("pid") and _pid_alive(job["pid"])):
                job["status"] = "failed"
                job["finished_at"] = job.get("finished_at") or datetime.now(UTC).isoformat()
                job["return_code"] = job.get("return_code") if job.get("return_code") is not None else -1
                persist(job)
            _JOBS[job["id"]] = job
        except (OSError, json.JSONDecodeError, KeyError):
            continue
    _LOADED = True


def add(job: dict) -> None:
    with _JOBS_LOCK:
        _JOBS[job["id"]] = job
        persist(job)


def update(job_id: str, **campos) -> dict | None:
    """Actualiza y persiste el job; devuelve una copia (o None si no existe)."""
    with _JOBS_LOCK:
        job = _JOBS.get(job_id)
        if not job:
            return None
        job.update(campos)
        persist(job)
        return dict(job)


def snapshot(job_id: str) -> dict:
    with _JOBS_LOCK:
        return dict(_JOBS.get(job_id) or {})


def get(job_id: str) -> dict | None:
    if not _JOB_ID_RE.fullmatch(str(job_id or "")):
        return None
    ensure_loaded()
    with _JOBS_LOCK:
        job = _JOBS.get(job_id)
    if job:
        return dict(job)
    path = _job_meta_path(job_id)
    if not os.path.isfile(path):
        return None
    with open(path, encoding="utf-8") as f:
        job = json.load(f)
    with _JOBS_LOCK:
        _JOBS[job_id] = job
    return dict(job)


def all_jobs() -> list[dict]:
    ensure_loaded()
    with _JOBS_LOCK:
        return [dict(j) for j in _JOBS.values()]


def list_jobs(
    limit: int = 20,
    stage_num: int | None = None,
    year: int | str | None = None,
    month: str | None = None,
) -> list[dict]:
    jobs = sorted(all_jobs(), key=lambda j: j.get("created_at", ""), reverse=True)
    if stage_num is not None:
        jobs = [j for j in jobs if j.get("stage_num") == stage_num]
    if year is not None and month:
        jobs = [j for j in jobs if str(j.get("year")) == str(year) and str(j.get("month")) == month]
    return jobs[:limit]


def jobs_for_period(year: int | str, month: str, limit: int = 80) -> list[dict]:
    return list_jobs(limit=limit, year=year, month=month)


def running_job_for_period(year: int | str, month: str, *, jobs: list[dict] | None = None) -> dict | None:
    jobs = jobs if jobs is not None else jobs_for_period(year, month)
    return next((j for j in jobs if j.get("status") == "running"), None)


def read_log(job_id: str, max_chars: int = 12000) -> str:
    job = get(job_id)
    log_path = (job or {}).get("log_path")
    if not log_path or not os.path.isfile(log_path):
        return ""
    with open(log_path, encoding="utf-8", errors="replace") as f:
        content = f.read()
    return content if len(content) <= max_chars else content[-max_chars:]


def store_lock(job_id: str, lock: PeriodLock) -> None:
    with _JOB_LOCKS_LOCK:
        _JOB_LOCKS[job_id] = lock


def release_lock(job_id: str) -> None:
    with _JOB_LOCKS_LOCK:
        lock = _JOB_LOCKS.pop(job_id, None)
    if lock is not None:
        try:
            lock.release()
        except Exception:
            pass
