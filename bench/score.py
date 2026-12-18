#!/usr/bin/env python3
"""Score olmOCR-Bench runs with the upstream scorer and write scores.json.

  python3 bench/score.py [run-name ...]     (default: every run under runs/olmocr)

Each run's Markdown is linked into $BENCH_DIR/olmocr/<run>/<suite>/<stem>_pg1_repeat1.md,
the layout the scorer expects, and scored by allenai/olmocr's bench/benchmark.py at a
pinned commit. Math tests render LaTeX with KaTeX in headless Chromium (Playwright).
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from olmocr_sample import bench_dir

OLMOCR_COMMIT = "f7cfe4c22098b154c76b6ec950d1c0a464eecf8d"
SCORER_DEPS = ["fuzzysearch==0.8.1", "rapidfuzz==3.14.3", "sequence-align==0.4.0", "syntok==1.4.4", "playwright==1.66.1",
               "lxml==6.2.1", "beautifulsoup4==4.15.0", "pypdf==6.4.1", "tqdm==4.70.2", "numpy==2.5.5", "pillow==13.0.0"]


def scorer_checkout() -> Path:
    src = bench_dir() / "olmocr-src"
    if not src.exists():
        subprocess.run(["git", "clone", "-q", "https://github.com/allenai/olmocr", str(src)], check=True)
    head = subprocess.run(["git", "-C", str(src), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    if head != OLMOCR_COMMIT:
        subprocess.run(["git", "-C", str(src), "fetch", "-q", "--depth", "1", "origin", OLMOCR_COMMIT], check=True)
        subprocess.run(["git", "-C", str(src), "checkout", "-q", OLMOCR_COMMIT], check=True)
    return src


def link_candidate(run: Path, data: Path) -> str:
    name = run.name
    dest = data / name
    if dest.exists():
        shutil.rmtree(dest)
    for md in run.rglob("*.md"):
        rel = md.relative_to(run)
        if "_assets" in rel.parts[0] or len(rel.parts) != 2:
            continue
        target = dest / rel.parent / f"{rel.stem}_pg1_repeat1.md"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.symlink_to(md)
    for pdf in (data / "pdfs").rglob("*.pdf"):  # a page without output scores as empty text
        rel = pdf.relative_to(data / "pdfs")
        target = dest / rel.parent / f"{rel.stem}_pg1_repeat1.md"
        if not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text("")
    return name


def parse(output: str, name: str) -> dict:
    block = output[output.index("Final Summary"):]
    block = block[block.index(name):]
    score = re.search(r"Average Score: ([\d.]+)% ± ([\d.]+)%", block)
    types = dict((t, float(v)) for t, v in re.findall(r"^\s{4}(\w+)\s*: ([\d.]+)% average pass rate", block, re.M))
    suites = {f: {"pct": float(p), "passed": int(a), "total": int(b)}
              for f, p, a, b in re.findall(r"^\s{8}(\S+)\s*: ([\d.]+)% \((\d+)/(\d+) tests\)", block, re.M)}
    return {"overall": float(score.group(1)), "ci95_half_width": float(score.group(2)),
            "by_test_type": types, "by_suite": suites}


def main() -> int:
    data = bench_dir() / "olmocr"
    runs_root = bench_dir() / "runs" / "olmocr"
    names = sys.argv[1:] or sorted(p.name for p in runs_root.iterdir() if p.is_dir())
    src = scorer_checkout()
    env = os.environ.copy()
    env["PYTHONPATH"] = str(src)
    install = ["uv", "run", "--no-project", "--python", "3.12", *[a for d in SCORER_DEPS for a in ("--with", d)]]
    subprocess.run([*install, "playwright", "install", "chromium"], check=True, env=env)
    scores_file = bench_dir() / "runs" / "scores.json"
    scores = json.loads(scores_file.read_text()) if scores_file.exists() else {}
    for name in names:
        link_candidate(runs_root / name, data)
        result = subprocess.run([*install, "python", "-m", "olmocr.bench.benchmark", "--dir", str(data), "--candidate", name],
                                capture_output=True, text=True, env=env)
        (runs_root / name / "score.txt").write_text(result.stdout + result.stderr)
        if "Final Summary" not in result.stdout:
            print(f"{name}: scorer failed, see {runs_root / name / 'score.txt'}")
            print(result.stdout[-2000:], result.stderr[-2000:])
            continue
        scores[name] = parse(result.stdout, name)
        print(name, scores[name]["overall"], "±", scores[name]["ci95_half_width"])
    scores_file.write_text(json.dumps(scores, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
