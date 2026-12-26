#!/usr/bin/env python3
"""Print the Markdown result tables from $BENCH_DIR/runs (scores.json and every run.json).

  python3 bench/report.py > /tmp/tables.md
"""

from __future__ import annotations

import json
from pathlib import Path

from olmocr_sample import bench_dir

SUITES = ["arxiv_math", "old_scans_math", "table_tests", "old_scans", "headers_footers", "multi_column", "long_tiny_text", "baseline"]
SUITE_NAMES = ["arXiv math", "scan math", "tables", "old scans", "headers/footers", "multi-column", "tiny text", "baseline"]


def load_runs(corpus: str) -> dict[str, dict]:
    root = bench_dir() / "runs" / corpus
    return {p.parent.name: json.loads(p.read_text()) for p in sorted(root.glob("*/run.json"))} if root.exists() else {}


def mb(value) -> str:
    return "–" if value in (None, 0) else (f"{value / 1024:.1f} GB" if value >= 1024 else f"{value:.0f} MB")


def accuracy_table() -> str:
    scores = json.loads((bench_dir() / "runs" / "scores.json").read_text())
    runs = load_runs("olmocr")
    rows = ["| Converter | Overall (95% CI) | " + " | ".join(SUITE_NAMES) + " | math tests | table tests | order tests | images |",
            "| --- | --- | " + " | ".join("---" for _ in SUITES) + " | --- | --- | --- | --- |"]
    for name, score in sorted(scores.items(), key=lambda kv: -kv[1]["overall"]):
        suites = [f'{score["by_suite"].get(s + ".jsonl", score["by_suite"].get(s, {})).get("pct", float("nan")):.1f}' for s in SUITES]
        types = [f'{score["by_test_type"].get(t, float("nan")):.1f}' for t in ("math", "table", "order")]
        images = runs.get(name, {}).get("images", "–")
        rows.append(f"| {name} | **{score['overall']:.1f}** ± {score['ci95_half_width']:.1f} | " + " | ".join(suites) + " | " + " | ".join(types) + f" | {images} |")
    return "\n".join(rows)


def files_ok(corpus: str, name: str, run: dict) -> int:
    """Non-empty outputs, recounted: runs made before run.py checked for empty Markdown counted them as OK."""
    if "chars" in run:
        return sum(1 for pdf, n in run["chars"].items() if n > 0 and pdf not in run.get("failed", []))
    return sum(1 for md in (bench_dir() / "runs" / corpus / name).rglob("*.md") if md.read_text(errors="replace").strip())


def resource_table(corpus: str) -> str:
    runs = load_runs(corpus)
    rows = ["| Run | Files OK | Wall time | Conversion time | Images | Peak RAM | Peak GPU memory | Python env | Model weights |",
            "| --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for name, run in runs.items():
        weights = sum(run.get("model_cache_mb", {}).values())
        rows.append(f"| {name} | {files_ok(corpus, name, run)}/{run['files_expected']} | {run['wall_seconds']:.0f} s | {run['convert_seconds']:.0f} s | "
                    f"{run['images']} | {mb(run['peak_rss_mb'])} | {mb(run['peak_gpu_mb'])} | {mb(run['env_mb'])} | {mb(weights)} |")
    return "\n".join(rows)


def per_doc_table() -> str:
    runs = load_runs("docs")
    docs = json.loads((Path(__file__).parent / "manifests" / "docs.json").read_text())["docs"]
    rows = ["| Run | " + " | ".join(f"{d['name']} ({d['pages']} p)" for d in docs) + " |",
            "| --- | " + " | ".join("---" for _ in docs) + " |"]
    for name, run in runs.items():
        cells = []
        for d in docs:
            seconds = run["per_file"].get(d["file"])
            failed = d["file"] in run.get("failed", [])
            cells.append("failed" if failed else ("–" if seconds is None else f"{seconds:.0f} s"))
        rows.append(f"| {name} | " + " | ".join(cells) + " |")
    return "\n".join(rows)


if __name__ == "__main__":
    print("## Accuracy (olmOCR-Bench sample)\n")
    print(accuracy_table())
    print("\n## Resources, olmOCR-Bench sample (210 single pages)\n")
    print(resource_table("olmocr"))
    print("\n## Resources, full documents\n")
    print(resource_table("docs"))
    print("\n## Per-document conversion time\n")
    print(per_doc_table())
    print("\n## Resources, two documents on CPU (paper and scan)\n")
    print(resource_table("docs-small"))
    print("\n## Resources, ten olmOCR-Bench pages on GPU (batch-size test)\n")
    print(resource_table("sub10"))
