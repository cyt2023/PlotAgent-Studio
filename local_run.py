"""Backward-compatible command-line entry point for MatPlotAgent-fixed."""
from __future__ import annotations

import argparse
import shutil
from pathlib import Path

from matplotagent_fixed.runner import load_benchmark_example, run_matplot_agent


def main() -> int:
    parser = argparse.ArgumentParser(description="Run MatPlotAgent locally")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--prompt")
    source.add_argument("--example", type=int)
    parser.add_argument("--data", action="append", default=[])
    parser.add_argument("--workspace", default="./workspace/local")
    parser.add_argument("--output", default="final.png")
    parser.add_argument("--no-visual-refine", action="store_true")
    parser.add_argument("--timeout", type=int, default=120)
    args = parser.parse_args()

    workspace = Path(args.workspace).resolve()
    prompt = args.prompt
    data_files = [Path(value) for value in args.data]
    if args.example is not None:
        prompt, data_files = load_benchmark_example(args.example)
    result = run_matplot_agent(
        prompt=prompt or "",
        data_path=data_files,
        output_root=workspace.parent,
        run_id=workspace.name,
        sample_id=str(args.example) if args.example is not None else None,
        timeout=args.timeout,
        visual_refine=not args.no_visual_refine,
    )
    if result.status != "completed":
        print(f"Failed: {result.error_message}. See {result.result_json_path}")
        return 1
    final = Path(result.final_image or "")
    requested = workspace / args.output
    if final != requested:
        shutil.copy2(final, requested)
    print(f"Done: {requested}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
