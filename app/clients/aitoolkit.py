"""AI Toolkit's own web API on HBL (used once Vyru runs there; until then the package is trained by hand).

Your earlier pipeline found: POST /api/jobs takes {name, gpu_ids: '0', job_config as an object}; GET
/api/jobs/<id>/start starts one job; GET /api/queue/0/start would start every queued job, so Vyru never calls it
and parks the others (stops them) before starting its own.
"""
from __future__ import annotations

from .http import JsonClient


class AIToolkit(JsonClient):
    service = "AI Toolkit"

    def add_job(self, name: str, job_config: dict) -> str:
        res = self.post("/api/jobs", {"name": name, "gpu_ids": "0", "job_config": job_config})
        return str(res.get("id") or (res.get("job") or {}).get("id"))

    def jobs(self) -> list[dict]:
        res = self.get("/api/jobs")
        return res.get("jobs", res) if isinstance(res, dict) else res

    def start(self, job_id: str) -> None:
        """Starts only this job: any other queued job is stopped first (never the whole queue)."""
        for j in self.jobs() or []:
            if str(j.get("id")) != str(job_id) and j.get("status") in ("queued", "running"):
                self.get(f"/api/jobs/{j['id']}/stop")
        self.get(f"/api/jobs/{job_id}/start")

    def status(self, job_id: str) -> dict:
        return self.get(f"/api/jobs/{job_id}")
