import os
import tempfile

from api import job_store
from api import operations as ops


def test_persist_and_reload_job(monkeypatch):
    with tempfile.TemporaryDirectory() as td:
        jobs_dir = os.path.join(td, "ops-jobs")
        os.makedirs(jobs_dir)

        monkeypatch.setattr(job_store, "jobs_dir", lambda: jobs_dir)
        job_store._JOBS.clear()
        job_store._LOADED = False

        job = {
            "id": "abc123de0f01",
            "stage_num": 0,
            "type": "stage0_test",
            "status": "success",
            "year": 2026,
            "month": "Mayo",
            "created_at": "2026-05-25T12:00:00+00:00",
            "log_path": os.path.join(jobs_dir, "abc123de0f01.log"),
            "pid": None,
            "return_code": 0,
            "finished_at": "2026-05-25T12:01:00+00:00",
        }
        job_store.persist(job)

        job_store._JOBS.clear()
        job_store._LOADED = False
        loaded = ops.get_job("abc123de0f01")
        assert loaded is not None
        assert loaded["status"] == "success"
        assert loaded["stage_num"] == 0

        listed = ops.list_jobs(limit=5)
        assert any(j["id"] == "abc123de0f01" for j in listed)
