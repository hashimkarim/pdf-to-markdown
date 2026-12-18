"""MinerU 4.x through its stateless CLI: `mineru-kit parse <dir> --tier $MINERU_TIER`.

One CLI call covers the whole corpus so models load once; MinerU does not
report per-file times, so timings.jsonl records the batch total once.
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input-dir", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    tier = os.environ["MINERU_TIER"]
    pdfs = sorted(args.input_dir.rglob("*.pdf"))
    with tempfile.TemporaryDirectory(prefix="mineru-") as tmp:
        flat = Path(tmp) / "in"
        flat.mkdir()
        names = {}
        for index, pdf in enumerate(pdfs):  # flatten: MinerU names outputs by file stem
            name = f"{index:04d}_{pdf.stem}"
            (flat / f"{name}.pdf").symlink_to(pdf)
            names[name] = pdf.relative_to(args.input_dir)
        out = Path(tmp) / "out"
        started = time.perf_counter()
        result = subprocess.run(["mineru-kit", "parse", str(flat), "-o", str(out), "--tier", tier])
        total = time.perf_counter() - started
        records = []
        for name, rel in names.items():
            dest = args.output_dir / rel.with_suffix(".md")
            dest.parent.mkdir(parents=True, exist_ok=True)
            found = sorted(out.rglob(f"{name}.md"))
            images = 0
            error = None if found else "no markdown produced"
            if found:
                text = found[0].read_text(encoding="utf-8")
                assets = dest.parent / f"{dest.stem}_assets"
                for image_dir in (found[0].parent / "images", found[0].parent / f"{name}_images"):
                    if image_dir.is_dir():
                        shutil.copytree(image_dir, assets, dirs_exist_ok=True)
                        text = text.replace(f"{image_dir.name}/", f"{assets.name}/")
                images = len(list(assets.iterdir())) if assets.is_dir() else 0
                dest.write_text(text, encoding="utf-8")
            records.append({"pdf": rel.as_posix(), "seconds": 0.0, "images": images, "error": error})
        records[0]["seconds"] = total  # batch total; see docstring
        with (args.output_dir / "timings.jsonl").open("w") as log:
            log.write(json.dumps({"setup_seconds": None, "batch_seconds": total}) + "\n")
            for record in records:
                log.write(json.dumps(record) + "\n")
    return result.returncode


if __name__ == "__main__":
    sys.exit(main())
