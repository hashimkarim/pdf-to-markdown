#!/usr/bin/env python3
"""Download the performance corpus into $BENCH_DIR/docs and verify checksums.

The scan is derived locally (rasterised, so it has no text layer):
  uv run --no-project --python 3.12 --with pypdfium2==5.15.2 --with pillow==13.0.0 bench/fetch_docs.py
"""

from __future__ import annotations

import hashlib
import json
import time
import urllib.request
from pathlib import Path

from olmocr_sample import bench_dir

HERE = Path(__file__).resolve().parent


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def download(url: str, dest: Path, expected: str) -> None:
    if dest.exists() and sha256(dest) == expected:
        return
    dest.unlink(missing_ok=True)
    partial = dest.with_suffix(".part")
    partial.unlink(missing_ok=True)
    for attempt in range(10):  # some government servers truncate; resume with Range
        have = partial.stat().st_size if partial.exists() else 0
        request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", "Range": f"bytes={have}-"})
        try:
            with urllib.request.urlopen(request, timeout=60) as response, partial.open("ab" if response.status == 206 else "wb") as out:
                while block := response.read(1 << 16):
                    out.write(block)
        except OSError as error:
            print(f"retry {attempt + 1}: {url}: {error}")
        if partial.exists() and sha256(partial) == expected:
            partial.rename(dest)
            return
        time.sleep(2)
    raise SystemExit(f"could not fetch {url} with sha256 {expected}")


def derive_scan(source: Path, dest: Path, first: int, last: int, dpi: int) -> None:
    import pypdfium2
    pdf = pypdfium2.PdfDocument(source)
    images = [pdf[i].render(scale=dpi / 72).to_pil().convert("L") for i in range(first - 1, last)]
    images[0].save(dest, save_all=True, append_images=images[1:], resolution=dpi)


def main() -> None:
    out = bench_dir() / "docs"
    out.mkdir(parents=True, exist_ok=True)
    for doc in json.loads((HERE / "manifests" / "docs.json").read_text())["docs"]:
        dest = out / doc["file"]
        if "url" in doc:
            download(doc["url"], dest, doc["sha256"])
        else:
            spec = doc["derive"]
            source = bench_dir() / "sources" / Path(spec["from_url"]).name
            source.parent.mkdir(parents=True, exist_ok=True)
            download(spec["from_url"], source, spec["from_sha256"])
            derive_scan(source, dest, spec["first_page"], spec["last_page"], spec["dpi"])
        print(f"ok {doc['name']}: {dest} sha256={sha256(dest)[:16]}")


if __name__ == "__main__":
    main()
