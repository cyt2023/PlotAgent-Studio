import json
from pathlib import Path

import pytest
from PIL import Image

from matplotagent_fixed import runner


def make_png(path: Path, color=(255, 0, 0)) -> None:
    Image.new("RGB", (16, 16), color).save(path, format="PNG")


def test_sha256_identical_and_changed(tmp_path: Path) -> None:
    first, same, different = tmp_path / "a", tmp_path / "b", tmp_path / "c"
    first.write_bytes(b"same")
    same.write_bytes(b"same")
    different.write_bytes(b"different")
    assert runner.files_are_identical(first, same)
    assert not runner.files_are_identical(first, different)


def test_sha256_missing_file(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        runner.sha256_file(tmp_path / "missing")


def test_invalid_png(tmp_path: Path) -> None:
    broken = tmp_path / "broken.png"
    broken.write_bytes(b"not a png")
    assert not runner.valid_png(broken)


def test_unchanged_skips_review_and_writes_result(tmp_path: Path, monkeypatch) -> None:
    data = tmp_path / "data.csv"
    data.write_text("x\n1\n", encoding="utf-8")
    monkeypatch.setattr(runner, "_generate", lambda *args, **kwargs: "# generated")
    monkeypatch.setattr(runner, "_inspect", lambda *args, **kwargs: "no changes")

    def fake_execute(code, work_dir, code_path, timeout):
        code_path.write_text(code, encoding="utf-8")
        make_png(work_dir / ("initial.png" if code_path.name == "initial_code.py" else "refined_candidate.png"))
        return True, "ok"

    monkeypatch.setattr(runner, "_execute", fake_execute)
    monkeypatch.setattr(runner, "_choose", lambda *args: pytest.fail("review must be skipped"))
    result = runner.run_matplot_agent("plot x", data, tmp_path / "out", run_id="same")
    assert result.status == "completed"
    assert result.comparison_status == "unchanged"
    assert result.review_skipped is True
    assert result.rollback_used is False
    payload = json.loads(Path(result.result_json_path).read_text(encoding="utf-8"))
    assert payload["initial_image_hash"] == payload["candidate_image_hash"]
    assert payload["review_skipped"] is True
    assert payload["final_image"] == "final.png"


def test_invalid_candidate_rolls_back(tmp_path: Path, monkeypatch) -> None:
    data = tmp_path / "data.csv"
    data.write_text("x\n1\n", encoding="utf-8")
    monkeypatch.setattr(runner, "_generate", lambda *args, **kwargs: "# generated")
    monkeypatch.setattr(runner, "_inspect", lambda *args, **kwargs: "feedback")

    def fake_execute(code, work_dir, code_path, timeout):
        code_path.write_text(code, encoding="utf-8")
        target = work_dir / ("initial.png" if code_path.name == "initial_code.py" else "refined_candidate.png")
        if code_path.name == "initial_code.py":
            make_png(target)
        else:
            target.write_bytes(b"broken")
        return True, "ok"

    monkeypatch.setattr(runner, "_execute", fake_execute)
    result = runner.run_matplot_agent("plot x", data, tmp_path / "out", run_id="rollback")
    assert result.status == "completed"
    assert result.comparison_status == "invalid_candidate"
    assert result.review_skipped is True
    assert result.rollback_used is True
    assert Path(result.final_image).read_bytes() == Path(result.initial_image).read_bytes()
    payload = json.loads(Path(result.result_json_path).read_text(encoding="utf-8"))
    assert payload["rollback_used"] is True
    assert payload["comparison_status"] == "invalid_candidate"


def test_runner_failure_is_structured(tmp_path: Path) -> None:
    result = runner.run_matplot_agent("plot", tmp_path / "missing.csv", tmp_path / "out", run_id="failed")
    assert result.status == "failed"
    assert result.stage == "failed"
    assert result.error_message
    assert Path(result.result_json_path).is_file()
