"""Shared loop for converter scripts: one process, many PDFs, per-file timing.

Each converter script defines setup() -> state and convert(state, pdf, assets_dir) -> markdown.
Output mirrors the input tree: <rel>.md plus <rel stem>_assets/ for images, and
timings.jsonl with one record per PDF (seconds, images, error).
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import traceback
from pathlib import Path


def run(setup, convert) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input-dir", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    pdfs = sorted(args.input_dir.rglob("*.pdf"))
    args.output_dir.mkdir(parents=True, exist_ok=True)
    started = time.perf_counter()
    state = setup()
    setup_seconds = time.perf_counter() - started
    failures = 0
    with (args.output_dir / "timings.jsonl").open("w") as log:
        log.write(json.dumps({"setup_seconds": setup_seconds}) + "\n")
        for index, pdf in enumerate(pdfs, 1):
            rel = pdf.relative_to(args.input_dir)
            dest = args.output_dir / rel.with_suffix(".md")
            assets = dest.parent / f"{dest.stem}_assets"
            dest.parent.mkdir(parents=True, exist_ok=True)
            t0 = time.perf_counter()
            error = None
            try:
                text = convert(state, pdf, assets)
                dest.write_text(text, encoding="utf-8")
            except Exception as exc:  # record and continue; a failed page scores zero
                failures += 1
                error = f"{type(exc).__name__}: {exc}"
                traceback.print_exc()
            seconds = time.perf_counter() - t0
            images = len(list(assets.iterdir())) if assets.is_dir() else 0
            log.write(json.dumps({"pdf": rel.as_posix(), "seconds": seconds, "images": images, "error": error}) + "\n")
            log.flush()
            print(f"[{index}/{len(pdfs)}] {rel} {seconds:.2f}s{' ERROR' if error else ''}", flush=True)
    return 1 if failures == len(pdfs) else 0


def main(setup, convert) -> None:
    sys.exit(run(setup, convert))
