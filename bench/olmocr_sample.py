#!/usr/bin/env python3
"""Select and prepare a fixed stratified sample of olmOCR-Bench.

  select   pick N PDFs per suite (seeded) from a full dataset download and
           write manifests/olmocr_sample.json with SHA-256 checksums
  prepare  build $BENCH_DIR/olmocr: pdfs/, filtered *.jsonl, checksums verified

The PDFs are never committed; the dataset (ODC-BY) is downloaded with
`hf download allenai/olmOCR-bench --repo-type dataset --revision <rev>`.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import shutil
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
MANIFEST = HERE / "manifests" / "olmocr_sample.json"
REVISION = "54a96a6fb6a2bd3b297e59869491db4d3625b711"


def bench_dir() -> Path:
    return Path(os.environ.get("BENCH_DIR", Path.home() / ".cache" / "convert-pdfs-bench")).expanduser()


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def select(dataset: Path, per_suite: int, seed: int) -> None:
    data = dataset / "bench_data"
    by_suite: dict[str, list[str]] = defaultdict(list)
    for jsonl in sorted(data.glob("*.jsonl")):
        pdfs = sorted({json.loads(line)["pdf"] for line in jsonl.read_text().splitlines() if line.strip()})
        by_suite[jsonl.stem] = pdfs
    rng = random.Random(seed)
    entries = []
    for suite, pdfs in sorted(by_suite.items()):
        for pdf in sorted(rng.sample(pdfs, min(per_suite, len(pdfs)))):
            entries.append({"suite": suite, "pdf": pdf, "sha256": sha256(data / "pdfs" / pdf)})
    MANIFEST.write_text(json.dumps({"dataset": "allenai/olmOCR-bench", "revision": REVISION,
                                    "seed": seed, "per_suite": per_suite, "pdfs": entries}, indent=1) + "\n")
    print(f"wrote {MANIFEST} ({len(entries)} PDFs)")


def prepare(dataset: Path) -> None:
    manifest = json.loads(MANIFEST.read_text())
    data = dataset / "bench_data"
    out = bench_dir() / "olmocr"
    if (out / "pdfs").exists():
        shutil.rmtree(out / "pdfs")
    keep = {entry["pdf"] for entry in manifest["pdfs"]}
    for entry in manifest["pdfs"]:
        src = data / "pdfs" / entry["pdf"]
        if sha256(src) != entry["sha256"]:
            raise SystemExit(f"checksum mismatch: {src}")
        dest = out / "pdfs" / entry["pdf"]
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dest)
    for jsonl in sorted(data.glob("*.jsonl")):
        lines = [line for line in jsonl.read_text().splitlines() if line.strip() and json.loads(line)["pdf"] in keep]
        (out / jsonl.name).write_text("\n".join(lines) + "\n")
    print(f"prepared {len(keep)} PDFs in {out}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["select", "prepare"])
    parser.add_argument("--dataset", type=Path, required=True, help="local olmOCR-bench download")
    parser.add_argument("--per-suite", type=int, default=30)
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args()
    if args.command == "select":
        select(args.dataset, args.per_suite, args.seed)
    else:
        prepare(args.dataset)


if __name__ == "__main__":
    main()
