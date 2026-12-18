"""Rust Indra OCR (oar-ocr's `oar indra`), one CLI call over all PDFs so models load once.

OAR_BIN: path to the `oar` binary; OAR_MODELS: indra-ocr v1.1.0 model folder;
OAR_MATH=1 adds --math. oar writes one Markdown file per page (<stem>_p<N>.md).
Stdlib only.
"""

import argparse
import json
import os
import re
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
    pdfs = sorted(args.input_dir.rglob("*.pdf"))
    with tempfile.TemporaryDirectory(prefix="oar-") as tmp:
        flat = Path(tmp) / "in"
        flat.mkdir()
        names = {}
        for index, pdf in enumerate(pdfs):
            name = f"f{index:04d}"
            (flat / f"{name}.pdf").symlink_to(pdf)
            names[name] = pdf.relative_to(args.input_dir)
        out = Path(tmp) / "out"
        command = [os.environ["OAR_BIN"], "indra", *sorted(str(p) for p in flat.iterdir()), "--device", "cpu",
                   "--workers", "1", "--dpi", "200", "--model-dir", os.environ["OAR_MODELS"], "-o", str(out)]
        if os.environ.get("OAR_MATH") == "1":
            command.append("--math")
        started = time.perf_counter()
        result = subprocess.run(command)
        total = time.perf_counter() - started
        with (args.output_dir / "timings.jsonl").open("w") as log:
            log.write(json.dumps({"setup_seconds": None, "batch_seconds": total}) + "\n")
            for i, (name, rel) in enumerate(names.items()):
                pages = sorted(out.glob(f"{name}_p*.md"), key=lambda p: int(re.search(r"_p(\d+)\.md$", p.name).group(1)))
                dest = args.output_dir / rel.with_suffix(".md")
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_text("\n\n".join(p.read_text(encoding="utf-8") for p in pages), encoding="utf-8")
                log.write(json.dumps({"pdf": rel.as_posix(), "seconds": total if i == 0 else 0.0, "images": 0,
                                      "error": None if pages else "no output"}) + "\n")
    return result.returncode


if __name__ == "__main__":
    sys.exit(main())
