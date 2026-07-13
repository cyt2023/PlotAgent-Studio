"""Local-only FastAPI service for Unity and other MatPlotAgent clients."""
from __future__ import annotations

import json
import os
import re
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse

from matplotagent_fixed.runner import RunResult, run_matplot_agent

SERVICE = "MatPlotAgent-fixed"
OUTPUT_ROOT = Path(os.getenv("MATPLOT_OUTPUT_ROOT", "./api_outputs")).resolve()
MAX_UPLOAD_BYTES = int(os.getenv("MATPLOT_MAX_UPLOAD_MB", "50")) * 1024 * 1024
ALLOWED_EXTENSIONS = {".csv", ".json", ".xlsx"}
JOB_ID_PATTERN = re.compile(r"^[0-9a-f]{32}$")
RUNNER_FUNCTION: Callable[..., RunResult] = run_matplot_agent


def sanitize_upload_name(filename: str | None) -> str:
    """Return a safe basename or raise a client-facing error."""
    if not filename:
        raise ValueError("Uploaded file must have a filename")
    if Path(filename).name != filename or "/" in filename or "\\" in filename:
        raise ValueError("Path components are not allowed in upload filenames")
    clean = re.sub(r"[^A-Za-z0-9._-]", "_", filename)
    if clean in {"", ".", ".."}:
        raise ValueError("Invalid upload filename")
    if Path(clean).suffix.lower() not in ALLOWED_EXTENSIONS:
        raise ValueError(f"Unsupported file type; allowed: {', '.join(sorted(ALLOWED_EXTENSIONS))}")
    return clean


def _job_dir(job_id: str) -> Path:
    if not JOB_ID_PATTERN.fullmatch(job_id):
        raise HTTPException(status_code=404, detail="Job not found")
    path = (OUTPUT_ROOT / job_id).resolve()
    if OUTPUT_ROOT != path.parent:
        raise HTTPException(status_code=404, detail="Job not found")
    return path


class JobStore:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._jobs: dict[str, dict[str, Any]] = {}
        self._executor = ThreadPoolExecutor(max_workers=max(1, int(os.getenv("MATPLOT_WORKERS", "2"))))

    def create(self, job_id: str) -> None:
        with self._lock:
            self._jobs[job_id] = {
                "job_id": job_id, "status": "queued", "stage": "queued", "progress": 0.0,
                "comparison_status": None, "review_skipped": False, "rollback_used": False,
                "error": None, "image_url": None, "code_url": None, "log_url": None,
                "result_url": None,
            }

    def get(self, job_id: str) -> dict[str, Any] | None:
        with self._lock:
            value = self._jobs.get(job_id)
            return dict(value) if value else None

    def recent(self) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(value) for value in reversed(list(self._jobs.values())[-50:])]

    def update(self, job_id: str, **values: Any) -> None:
        with self._lock:
            if job_id in self._jobs:
                self._jobs[job_id].update(values)

    def submit(self, job_id: str, prompt: str, data_path: Path, sample_id: str | None) -> None:
        self._executor.submit(self._run, job_id, prompt, data_path, sample_id)

    def _run(self, job_id: str, prompt: str, data_path: Path, sample_id: str | None) -> None:
        self.update(job_id, status="running", stage="loading_data", progress=0.05)

        def callback(stage: str, progress: float) -> None:
            self.update(job_id, status="running", stage=stage, progress=progress)

        try:
            result = RUNNER_FUNCTION(prompt=prompt, data_path=data_path, output_root=OUTPUT_ROOT,
                                     run_id=job_id, sample_id=sample_id, status_callback=callback)
            if result.status == "completed":
                self.update(
                    job_id, status="completed", stage="completed", progress=1.0,
                    comparison_status=result.comparison_status,
                    review_skipped=result.review_skipped, rollback_used=result.rollback_used,
                    image_url=f"/jobs/{job_id}/image", code_url=f"/jobs/{job_id}/code",
                    log_url=f"/jobs/{job_id}/log", result_url=f"/jobs/{job_id}/result")
            else:
                self.update(job_id, status="failed", stage="failed", progress=1.0,
                            comparison_status=result.comparison_status,
                            review_skipped=result.review_skipped, rollback_used=result.rollback_used,
                            error=result.error_message, result_url=f"/jobs/{job_id}/result")
        except Exception as exc:  # protects the API process from runner failures
            self.update(job_id, status="failed", stage="failed", progress=1.0,
                        error=f"Runner failed: {exc}")


jobs = JobStore()
app = FastAPI(title=SERVICE)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[value.strip() for value in os.getenv(
        "MATPLOT_CORS_ORIGINS", "http://localhost,http://127.0.0.1,null").split(",")],
    allow_credentials=False, allow_methods=["GET", "POST"], allow_headers=["*"],
)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": SERVICE}


@app.post("/jobs", status_code=202)
async def create_job(prompt: str = Form(...), data: UploadFile = File(...),
                     sample_id: str | None = Form(None)) -> dict[str, str]:
    if not prompt.strip():
        raise HTTPException(status_code=400, detail="prompt must not be empty")
    try:
        filename = sanitize_upload_name(data.filename)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    job_id = uuid.uuid4().hex
    directory = _job_dir(job_id)
    directory.mkdir(parents=True, exist_ok=False)
    target = directory / filename
    size = 0
    try:
        with target.open("wb") as stream:
            while chunk := await data.read(1024 * 1024):
                size += len(chunk)
                if size > MAX_UPLOAD_BYTES:
                    raise HTTPException(status_code=413, detail="Upload exceeds configured size limit")
                stream.write(chunk)
    except Exception:
        target.unlink(missing_ok=True)
        raise
    finally:
        await data.close()
    jobs.create(job_id)
    jobs.submit(job_id, prompt.strip(), target, sample_id)
    return {"job_id": job_id, "status": "queued", "status_url": f"/jobs/{job_id}"}


@app.get("/jobs")
def list_jobs() -> list[dict[str, Any]]:
    return jobs.recent()


@app.get("/jobs/{job_id}")
def job_status(job_id: str) -> dict[str, Any]:
    _job_dir(job_id)
    value = jobs.get(job_id)
    if value is None:
        result_file = OUTPUT_ROOT / job_id / "result.json"
        if not result_file.is_file():
            raise HTTPException(status_code=404, detail="Job not found")
        payload = json.loads(result_file.read_text(encoding="utf-8"))
        completed = payload.get("status") == "completed"
        value = {
            "job_id": job_id, "status": payload.get("status", "failed"),
            "stage": payload.get("stage", "failed"), "progress": 1.0,
            "comparison_status": payload.get("comparison_status"),
            "review_skipped": payload.get("review_skipped", False),
            "rollback_used": payload.get("rollback_used", False),
            "error": payload.get("error_message"),
            "image_url": f"/jobs/{job_id}/image" if completed else None,
            "code_url": f"/jobs/{job_id}/code" if completed else None,
            "log_url": f"/jobs/{job_id}/log", "result_url": f"/jobs/{job_id}/result",
        }
    return value


def _resource(job_id: str, filename: str) -> Path:
    directory = _job_dir(job_id)
    path = (directory / filename).resolve()
    if path.parent != directory or not path.is_file():
        raise HTTPException(status_code=404, detail=f"Resource not found: {filename}")
    return path


@app.get("/jobs/{job_id}/image")
def final_image(job_id: str) -> FileResponse:
    return FileResponse(_resource(job_id, "final.png"), media_type="image/png")


@app.get("/jobs/{job_id}/initial-image")
def initial_image(job_id: str) -> FileResponse:
    return FileResponse(_resource(job_id, "initial.png"), media_type="image/png")


@app.get("/jobs/{job_id}/candidate-image")
def candidate_image(job_id: str) -> FileResponse:
    return FileResponse(_resource(job_id, "refined_candidate.png"), media_type="image/png")


@app.get("/jobs/{job_id}/code")
def final_code(job_id: str) -> PlainTextResponse:
    return PlainTextResponse(_resource(job_id, "final_code.py").read_text(encoding="utf-8"),
                             media_type="text/x-python")


@app.get("/jobs/{job_id}/log")
def job_log(job_id: str) -> PlainTextResponse:
    return PlainTextResponse(_resource(job_id, "run.log").read_text(encoding="utf-8"),
                             media_type="text/plain")


@app.get("/jobs/{job_id}/result")
def job_result(job_id: str) -> JSONResponse:
    return JSONResponse(json.loads(_resource(job_id, "result.json").read_text(encoding="utf-8")))


def main() -> None:
    import uvicorn
    uvicorn.run("api_server:app", host=os.getenv("MATPLOT_API_HOST", "127.0.0.1"),
                port=int(os.getenv("MATPLOT_API_PORT", "8000")), reload=False)


if __name__ == "__main__":
    main()
