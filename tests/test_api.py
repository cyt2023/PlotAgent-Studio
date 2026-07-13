import json
import time
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image

import api_server
from matplotagent_fixed.runner import RunResult


def make_png(path: Path) -> None:
    Image.new("RGB", (8, 8), "blue").save(path)


def configure_api(tmp_path: Path, monkeypatch, *, fail: bool = False) -> TestClient:
    monkeypatch.setattr(api_server, "OUTPUT_ROOT", tmp_path / "outputs")
    monkeypatch.setattr(api_server, "jobs", api_server.JobStore())

    def fake_runner(prompt, data_path, output_root, run_id, sample_id=None, status_callback=None, **kwargs):
        work = output_root / run_id
        if status_callback:
            status_callback("executing", 0.5)
        if fail:
            payload = RunResult(run_id, "failed", "failed", str(work), error_message="fake failure")
        else:
            make_png(work / "initial.png")
            make_png(work / "final.png")
            (work / "final_code.py").write_text("print('ok')\n", encoding="utf-8")
            (work / "run.log").write_text("completed\n", encoding="utf-8")
            payload = RunResult(
                run_id, "completed", "completed", str(work),
                initial_image=str(work / "initial.png"), final_image=str(work / "final.png"),
                final_code_path=str(work / "final_code.py"), log_path=str(work / "run.log"),
                comparison_status="unchanged", review_skipped=True, rollback_used=False)
        result_path = work / "result.json"
        payload.result_json_path = str(result_path)
        result_path.write_text(json.dumps(payload.to_dict()), encoding="utf-8")
        return payload

    monkeypatch.setattr(api_server, "RUNNER_FUNCTION", fake_runner)
    return TestClient(api_server.app)


def wait_for(client: TestClient, job_id: str) -> dict:
    for _ in range(100):
        payload = client.get(f"/jobs/{job_id}").json()
        if payload["status"] in {"completed", "failed"}:
            return payload
        time.sleep(0.01)
    raise AssertionError("job did not finish")


def test_health(tmp_path: Path, monkeypatch) -> None:
    client = configure_api(tmp_path, monkeypatch)
    assert client.get("/health").json() == {"status": "ok", "service": "MatPlotAgent-fixed"}


def test_filename_validation() -> None:
    assert api_server.sanitize_upload_name("data.csv") == "data.csv"
    for name in ("../data.csv", "folder/data.csv", "data.exe"):
        try:
            api_server.sanitize_upload_name(name)
            assert False, name
        except ValueError:
            pass


def test_create_job_and_completed_resources(tmp_path: Path, monkeypatch) -> None:
    client = configure_api(tmp_path, monkeypatch)
    response = client.post("/jobs", data={"prompt": "plot x"}, files={"data": ("data.csv", b"x\n1\n", "text/csv")})
    assert response.status_code == 202
    job_id = response.json()["job_id"]
    status = wait_for(client, job_id)
    assert status["status"] == "completed"
    assert status["comparison_status"] == "unchanged"
    assert status["review_skipped"] is True
    assert status["image_url"] == f"/jobs/{job_id}/image"
    assert client.get(status["image_url"]).headers["content-type"] == "image/png"
    assert "print" in client.get(status["code_url"]).text
    assert client.get(status["log_url"]).status_code == 200
    assert client.get(status["result_url"]).json()["review_skipped"] is True


def test_bad_extension_and_missing_job(tmp_path: Path, monkeypatch) -> None:
    client = configure_api(tmp_path, monkeypatch)
    response = client.post("/jobs", data={"prompt": "plot"}, files={"data": ("bad.exe", b"x", "application/octet-stream")})
    assert response.status_code == 400
    assert client.get("/jobs/00000000000000000000000000000000").status_code == 404


def test_runner_failure_does_not_crash_api(tmp_path: Path, monkeypatch) -> None:
    client = configure_api(tmp_path, monkeypatch, fail=True)
    response = client.post("/jobs", data={"prompt": "plot"}, files={"data": ("data.json", b"{}", "application/json")})
    status = wait_for(client, response.json()["job_id"])
    assert status["status"] == "failed"
    assert status["error"] == "fake failure"
    assert client.get("/health").status_code == 200
