"""Reusable MatPlotAgent runner with structured results and safe image selection."""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Sequence

from openai import APIConnectionError, APIStatusError, OpenAI
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
BENCHMARK = ROOT / "benchmark_data"
StatusCallback = Callable[[str, float], None]


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass
class RunResult:
    run_id: str
    status: str
    stage: str
    work_dir: str
    input_data_path: str | None = None
    initial_image: str | None = None
    refined_candidate_image: str | None = None
    final_image: str | None = None
    initial_code_path: str | None = None
    refined_code_path: str | None = None
    final_code_path: str | None = None
    log_path: str | None = None
    result_json_path: str | None = None
    comparison_status: str | None = None
    review_skipped: bool = False
    rollback_used: bool = False
    error_message: str | None = None
    started_at: str = ""
    finished_at: str | None = None
    initial_image_hash: str | None = None
    candidate_image_hash: str | None = None

    def to_dict(self, relative_to: Path | None = None) -> dict:
        """Serialize the result, optionally making artifact paths portable."""
        payload = asdict(self)
        if relative_to is not None:
            base = relative_to.resolve()
            for key in (
                "input_data_path", "initial_image", "refined_candidate_image", "final_image",
                "initial_code_path", "refined_code_path", "final_code_path", "log_path",
                "result_json_path",
            ):
                value = payload.get(key)
                if value:
                    try:
                        payload[key] = str(Path(value).resolve().relative_to(base)).replace("\\", "/")
                    except ValueError:
                        payload[key] = Path(value).name
        return payload


def sha256_file(path: Path) -> str:
    """Return the SHA-256 digest of an existing regular file."""
    if not path.is_file():
        raise FileNotFoundError(path)
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def files_are_identical(path_a: Path, path_b: Path) -> bool:
    """Compare two files by SHA-256, never by metadata."""
    return sha256_file(path_a) == sha256_file(path_b)


def valid_png(path: Path, max_pixels: int = 100_000_000) -> bool:
    """Validate PNG structure and reject empty or unreasonably large images."""
    if not path.is_file() or path.stat().st_size == 0:
        return False
    try:
        with Image.open(path) as image:
            if image.format != "PNG" or image.width * image.height > max_pixels:
                return False
            image.verify()
        return True
    except (OSError, SyntaxError, Image.DecompressionBombError):
        return False


def _api_client() -> OpenAI:
    provider = os.getenv("MATPLOT_PROVIDER", "").lower()
    use_qwen = provider == "qwen" or (not provider and bool(os.getenv("DASHSCOPE_API_KEY")))
    key = os.getenv("DASHSCOPE_API_KEY") if use_qwen else os.getenv("OPENAI_API_KEY")
    if not key:
        name = "DASHSCOPE_API_KEY" if use_qwen else "OPENAI_API_KEY"
        raise RuntimeError(f"Missing {name}. Set it before running.")
    default_url = ("https://dashscope.aliyuncs.com/compatible-mode/v1" if use_qwen
                   else "https://api.openai.com/v1")
    return OpenAI(api_key=key, base_url=os.getenv("OPENAI_BASE_URL", default_url))


def _model(vision: bool = False) -> str:
    provider = os.getenv("MATPLOT_PROVIDER", "").lower()
    use_qwen = provider == "qwen" or (not provider and bool(os.getenv("DASHSCOPE_API_KEY")))
    default = "qwen-vl-max" if use_qwen else "gpt-4.1-mini"
    return os.getenv("MATPLOT_VISION_MODEL" if vision else "MATPLOT_MODEL", default)


def _complete(messages: list[dict], max_tokens: int = 5000, vision: bool = False) -> str:
    try:
        response = _api_client().chat.completions.create(
            model=_model(vision), messages=messages, temperature=0,
            max_completion_tokens=max_tokens)
    except APIConnectionError as exc:
        raise RuntimeError("Cannot connect to the configured model API.") from exc
    except APIStatusError as exc:
        detail = getattr(exc, "body", None) or str(exc)
        raise RuntimeError(f"Model API request failed ({exc.status_code}): {detail}") from exc
    return response.choices[0].message.content or ""


def _code_from(answer: str) -> str:
    blocks = re.findall(r"```(?:python)?\s*([\s\S]*?)```", answer, re.I)
    return "\n".join(blocks).strip() if blocks else answer.strip()


def _data_context(work_dir: Path) -> str:
    entries: list[str] = []
    for path in sorted(work_dir.iterdir()):
        if not path.is_file() or path.suffix.lower() in {".png", ".py", ".log"}:
            continue
        entry = f"- {path.name}"
        if path.suffix.lower() in {".csv", ".tsv", ".json", ".txt"}:
            try:
                entry += "\n  Exact content preview:\n" + path.read_text(
                    encoding="utf-8", errors="replace")[:4000]
            except OSError:
                pass
        entries.append(entry)
    return "\n".join(entries)


def static_plot_warnings(code: str) -> list[str]:
    """Return deterministic warnings for common histogram reference-line mistakes."""
    warnings: list[str] = []
    for axis in set(re.findall(r"\b(\w+)\.hist\s*\(", code)):
        horizontal = bool(re.search(
            rf"\b{re.escape(axis)}\.hist\s*\([^\n]*orientation\s*=\s*['\"]horizontal['\"]", code))
        wrong, right = (("axvline", "axhline") if horizontal else ("axhline", "axvline"))
        if re.search(rf"\b{re.escape(axis)}\.{wrong}\s*\(", code):
            warnings.append(
                f"{axis}.hist is {'horizontal' if horizontal else 'vertical'}, but {axis}.{wrong} is used; "
                f"verify whether data-valued lines should use {axis}.{right}.")
    return warnings


def _generate(prompt: str, work_dir: Path, output: str, feedback: str = "", previous: str = "") -> str:
    request = f"""Write a complete Python script for this scientific visualization request:
{prompt}

Working-directory files:
{_data_context(work_dir) or '- none'}

Read files by relative path, use a non-interactive backend, do not invent data
when input data exists, and save the final figure as {output}. Return only one
fenced Python code block. Keep figsize at or below 20x20 inches and dpi at or
below 200. Keep annotations inside axes and avoid unsafe tight bounding boxes."""
    if feedback:
        request += f"""

Modify the previous script instead of redesigning it. Apply only findings
supported by the request, data, image, and code. Preserve correct column names,
statistics, and chart types. Audit each subplot's data axis.

Previous script:
```python
{previous}
```

Findings:
{feedback}
"""
    return _code_from(_complete([
        {"role": "system", "content": "You are an expert scientific visualization programmer."},
        {"role": "user", "content": request}]))


def _execute(code: str, work_dir: Path, code_path: Path, timeout: int) -> tuple[bool, str]:
    code_path.write_text(code, encoding="utf-8")
    env = os.environ.copy()
    env.setdefault("MPLBACKEND", "Agg")
    try:
        result = subprocess.run([sys.executable, code_path.name], cwd=work_dir, env=env,
                                capture_output=True, text=True, timeout=timeout, shell=False)
        return result.returncode == 0, (result.stdout or "") + (result.stderr or "")
    except subprocess.TimeoutExpired as exc:
        return False, f"Execution timed out after {timeout}s.\n{exc}"


def _inspect(prompt: str, image: Path, code: str, context: str) -> str:
    encoded = base64.b64encode(image.read_bytes()).decode("ascii")
    text = f"""Review this plot using the request, exact code, and data context.
For every subplot identify its variable, data axis, other-axis meaning, and
whether axhline/axvline matches. Name exact offending expressions. Do not
provide replacement code or speculate against supplied data.

Request: {prompt}
Data context: {context}
Code:
```python
{code}
```
Static warnings: {chr(10).join(static_plot_warnings(code)) or 'none'}"""
    return _complete([{"role": "user", "content": [
        {"type": "text", "text": text},
        {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{encoded}"}}
    ]}], 2500, vision=True)


def _choose(prompt: str, initial: Path, candidate: Path, initial_code: str, refined_code: str) -> tuple[str, str]:
    def image(path: Path) -> dict:
        value = base64.b64encode(path.read_bytes()).decode("ascii")
        return {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{value}"}}
    text = f"""Compare INITIAL (image 1) and REFINED (image 2) against the request.
Check axis semantics, visible marks, scales, labels, layout, and requirements.
Return first line exactly CHOICE: INITIAL or CHOICE: REFINED, then reasons.
Request: {prompt}
INITIAL code:\n```python\n{initial_code}\n```
REFINED code:\n```python\n{refined_code}\n```"""
    review = _complete([{"role": "user", "content": [
        {"type": "text", "text": text}, image(initial), image(candidate)]}], 2000, vision=True)
    first = review.strip().splitlines()[0].strip().upper() if review.strip() else ""
    return ("refined" if first == "CHOICE: REFINED" else "initial"), review


def load_benchmark_example(example_id: int) -> tuple[str, list[Path]]:
    """Return a MatPlotBench prompt and its available input files."""
    items = json.loads((BENCHMARK / "benchmark_instructions.json").read_text(encoding="utf-8"))
    item = next((x for x in items if int(x["id"]) == example_id), None)
    if item is None:
        raise ValueError(f"Unknown benchmark example: {example_id}")
    data_dir = BENCHMARK / "data" / str(example_id)
    return item["simple_instruction"], [p for p in data_dir.iterdir() if p.is_file()] if data_dir.exists() else []


def run_matplot_agent(
    prompt: str,
    data_path: Path | Sequence[Path],
    output_root: Path,
    run_id: str | None = None,
    sample_id: str | None = None,
    *,
    timeout: int = 120,
    visual_refine: bool = True,
    status_callback: StatusCallback | None = None,
) -> RunResult:
    """Run one isolated plotting job and return a structured result."""
    run_id = run_id or uuid.uuid4().hex
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", run_id):
        raise ValueError("run_id contains unsupported characters")
    work_dir = output_root.resolve() / run_id
    work_dir.mkdir(parents=True, exist_ok=True)
    for stale_name in (
        "request.json", "initial_code.py", "refined_code.py", "final_code.py",
        "initial.png", "refined_candidate.png", "final.png", "visual_feedback.txt",
        "selection_review.txt", "run.log", "result.json",
    ):
        (work_dir / stale_name).unlink(missing_ok=True)
    result_path = work_dir / "result.json"
    run_log = work_dir / "run.log"
    result = RunResult(run_id=run_id, status="running", stage="loading_data",
                       work_dir=str(work_dir), log_path=str(run_log),
                       result_json_path=str(result_path), started_at=utc_now())
    log_lines: list[str] = []

    def update(stage: str, progress: float, message: str = "") -> None:
        result.stage = stage
        if message:
            log_lines.append(f"[{utc_now()}] {stage}: {message}")
            run_log.write_text("\n".join(log_lines) + "\n", encoding="utf-8")
        if status_callback:
            status_callback(stage, progress)

    def persist() -> None:
        result_path.write_text(json.dumps(result.to_dict(work_dir), ensure_ascii=False, indent=2), encoding="utf-8")

    try:
        paths = [data_path] if isinstance(data_path, Path) else list(data_path)
        if not paths:
            raise ValueError("At least one input data file is required")
        copied: list[Path] = []
        for source in paths:
            source = Path(source).resolve()
            if not source.is_file():
                raise FileNotFoundError(source)
            target = work_dir / source.name
            if source != target.resolve():
                shutil.copy2(source, target)
            copied.append(target)
        result.input_data_path = str(copied[0])
        (work_dir / "request.json").write_text(json.dumps(
            {"run_id": run_id, "sample_id": sample_id, "prompt": prompt,
             "input_files": [p.name for p in copied]}, ensure_ascii=False, indent=2), encoding="utf-8")

        initial_image = work_dir / "initial.png"
        initial_code_path = work_dir / "initial_code.py"
        update("generating_code", 0.15, "Generating initial plotting code")
        code = _generate(prompt, work_dir, initial_image.name)
        update("executing", 0.28, "Executing initial code")
        ok, execution_log = _execute(code, work_dir, initial_code_path, timeout)
        log_lines.append(execution_log)
        if not valid_png(initial_image):
            update("repairing", 0.38, "Initial output invalid; requesting one repair")
            repair = _generate(prompt, work_dir, initial_image.name,
                "Execution failed or no safe PNG was created:\n" + execution_log[-6000:], code)
            code = repair
            ok, repair_log = _execute(code, work_dir, initial_code_path, timeout)
            log_lines.append(repair_log)
        if not valid_png(initial_image):
            raise RuntimeError("Generation failed to create a valid initial.png")
        result.initial_image = str(initial_image)
        result.initial_code_path = str(initial_code_path)
        result.initial_image_hash = sha256_file(initial_image)
        final_image = work_dir / "final.png"
        final_code = work_dir / "final_code.py"

        if not visual_refine:
            shutil.copy2(initial_image, final_image)
            shutil.copy2(initial_code_path, final_code)
            result.comparison_status = "initial_only"
            result.review_skipped = True
        else:
            update("static_check", 0.48, "Running static checks")
            feedback = _inspect(prompt, initial_image, code, _data_context(work_dir))
            (work_dir / "visual_feedback.txt").write_text(feedback, encoding="utf-8")
            update("refining", 0.62, "Generating refined candidate")
            candidate = work_dir / "refined_candidate.png"
            refined_code_path = work_dir / "refined_code.py"
            refined = _generate(prompt, work_dir, candidate.name, feedback, code)
            ok, refined_log = _execute(refined, work_dir, refined_code_path, timeout)
            log_lines.append(refined_log)
            result.refined_code_path = str(refined_code_path)
            if not valid_png(candidate):
                shutil.copy2(initial_image, final_image)
                shutil.copy2(initial_code_path, final_code)
                result.comparison_status = "invalid_candidate"
                result.review_skipped = True
                result.rollback_used = True
                update("finalizing", 0.9, "Invalid candidate; rolled back to initial")
            else:
                result.refined_candidate_image = str(candidate)
                result.candidate_image_hash = sha256_file(candidate)
                update("comparing", 0.75, "Comparing image hashes")
                if files_are_identical(initial_image, candidate):
                    shutil.copy2(candidate, final_image)
                    shutil.copy2(refined_code_path, final_code)
                    result.comparison_status = "unchanged"
                    result.review_skipped = True
                    update("finalizing", 0.9, "Images are byte-identical; visual review skipped")
                else:
                    update("reviewing", 0.82, "Reviewing initial and refined images")
                    choice, review = _choose(prompt, initial_image, candidate, code, refined)
                    (work_dir / "selection_review.txt").write_text(review, encoding="utf-8")
                    if choice == "refined":
                        shutil.copy2(candidate, final_image)
                        shutil.copy2(refined_code_path, final_code)
                        result.comparison_status = "refined_selected"
                    else:
                        shutil.copy2(initial_image, final_image)
                        shutil.copy2(initial_code_path, final_code)
                        result.comparison_status = "initial_selected"
                        result.rollback_used = True
        result.final_image = str(final_image)
        result.final_code_path = str(final_code)
        result.status = "completed"
        result.stage = "completed"
        result.finished_at = utc_now()
        update("completed", 1.0, f"Completed with {result.comparison_status}")
        persist()
        return result
    except Exception as exc:
        result.status = "failed"
        result.stage = "failed"
        result.error_message = str(exc)
        result.finished_at = utc_now()
        update("failed", 1.0, str(exc))
        persist()
        return result
