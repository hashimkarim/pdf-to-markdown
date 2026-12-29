"""Convert with mineru-rs or marker-rs: small programs that need no Python packages."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.request
import zipfile

import blocks
from output_utils import publish_output

GITHUB = "https://github.com/hashimkarim"
MINERU = f"{GITHUB}/mineru-rs/releases/download/v4.5.6"
MARKER = f"{GITHUB}/marker-rs/releases/download/v2.2.1"
# (system, machine) -> quality -> archive and its SHA-256. Systems that are not
# here use the Python pipeline.
PACKAGES = {
    ("Linux", "x86_64"): {
        "light": (f"{MARKER}/marker-rs-linux-x64.tar.gz", "66ed5a241c961aa7549d9c32f81ab5c9cecb12ce3dd1730d16a8d74008762664"),
        "standard": (f"{MINERU}/mineru-rs-linux-x64-cpu.tar.gz", "4a10cba7940b47edb93a90fa1763a6e4c394d6d7b8b6ee30a19bde5497036549"),
        "best": (f"{MINERU}/mineru-rs-linux-x64.tar.gz", "247167624cacd0507136968840d8b6688dafa6c8d703db4cc93bf952faf085dd"),
    },
}
ENGINES = {"light": "marker-rs 2.2.1 fast", "standard": "mineru-rs 4.5.6 basic", "best": "mineru-rs 4.5.6 standard"}
# `standard` took up to 4.5 GB on four cores (docs/PORT.md of mineru-rs), `light` 2.8.
STANDARD_FREE_GIB = 5
STANDARD_THREADS = 4


def packages() -> dict[str, tuple[str, str]]:
    return PACKAGES.get((platform.system(), platform.machine()), {})


def free_gib() -> float:
    """Memory that can be had without swapping; 0 if the system does not say."""
    try:
        for line in Path("/proc/meminfo").read_text().splitlines():
            if line.startswith("MemAvailable:"):
                return int(line.split()[1]) / 2**20
    except OSError:
        pass
    return 0


def pick(free: float, threads: int) -> str:
    """The quality for a computer when none is asked for."""
    return "standard" if free >= STANDARD_FREE_GIB and threads >= STANDARD_THREADS else "light"


def share(processors: list[int], core_of, percent: int) -> list[int]:
    """`percent` of the processors, at least one; second threads of a core come last."""
    seen: dict[str, int] = {}
    ranked = []
    for processor in processors:
        core = core_of(processor)
        ranked.append((seen.get(core, 0), processor))
        seen[core] = seen.get(core, 0) + 1
    return [p for _, p in sorted(ranked)][:max(1, len(processors) * percent // 100)]


def core_of(processor: int) -> str:
    try:
        return Path(f"/sys/devices/system/cpu/cpu{processor}/topology/thread_siblings_list").read_text()
    except OSError:
        return str(processor)


def limiter(percent: int):
    """What a started program does first: keep to its processors and let others go first."""
    kept = share(sorted(os.sched_getaffinity(0)), core_of, percent)

    def limit() -> None:
        os.sched_setaffinity(0, kept)
        os.nice(10)

    return limit


def cache_dir() -> Path:
    base = os.environ.get("CONVERT_PDFS_CACHE")
    if base:
        return Path(base).expanduser()
    return Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "pdf-to-markdown"


def install(quality: str) -> Path:
    """The folder with the programs, downloaded and checked the first time."""
    url, checksum = packages()[quality]
    home = cache_dir() / checksum[:16]
    if not home.is_dir():
        home.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=".download-", dir=home.parent) as temporary:
            archive = Path(temporary) / "package.tar.gz"
            print(f"download: {url}", flush=True)
            digest = hashlib.sha256()
            with urllib.request.urlopen(url, timeout=60) as response, archive.open("wb") as out:
                while block := response.read(1 << 20):
                    digest.update(block)
                    out.write(block)
            if digest.hexdigest() != checksum:
                raise ValueError(f"checksum of {url} is wrong; nothing was installed")
            unpacked = Path(temporary) / "unpacked"
            with tarfile.open(archive) as tar:  # trusted: the checksum is pinned
                if hasattr(tarfile, "data_filter"):  # else Python 3.12 warns
                    tar.extraction_filter = tarfile.data_filter
                tar.extractall(unpacked)
            try:
                unpacked.rename(home)
            except OSError:
                if not home.is_dir():  # else another run was faster
                    raise
    return next(path for path in home.iterdir() if path.is_dir())


def command(quality: str, programs: Path, pdf: Path, out: Path, force_ocr: bool, disable_ocr: bool,
            output_format: str = "markdown") -> list[str]:
    if quality == "light":
        return [str(programs / "marker_single"), str(pdf), "--output_dir", str(out), "--disable_tqdm",
                "--mode", "no_ocr" if disable_ocr else "fast", "--extract_figures", "--output_format", output_format,
                *(["--force_ocr"] if force_ocr else [])]
    return [str(programs / "mineru-kit"), "parse", str(pdf), "--tier", "basic" if quality == "standard" else "standard",
            "--format", "zip", "--output", str(out / "result.zip"),
            "--ocr-mode", "ocr" if force_ocr else "txt" if disable_ocr else "auto"]


def block_reader(quality: str, out: Path):
    """What reads the blocks of a conversion in `out`, given where its images went."""
    def read(images: dict[str, str]) -> list[dict]:
        if quality == "light":
            file = next(path for path in (out / "chunks").rglob("*.json") if not path.name.endswith("_meta.json"))
            return blocks.from_marker(json.loads(file.read_text(encoding="utf-8")), images)
        return blocks.from_mineru(json.loads((out / "structured_content.json").read_text(encoding="utf-8")), images)

    return read


def convert(pdf: Path, dest_md: Path, quality: str, cpu_limit: int, force_ocr: bool, disable_ocr: bool,
            form: str = "markdown") -> bool:
    programs = install(quality)
    print(f"convert: {pdf} ({ENGINES[quality]})", flush=True)
    started = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="convert-pdf-") as temporary:
        out = Path(temporary)
        commands = [command(quality, programs, pdf, out, force_ocr, disable_ocr)]
        if quality == "light" and form != "markdown":  # marker-rs writes one format at a time
            commands.append(command(quality, programs, pdf, out / "chunks", force_ocr, disable_ocr, "chunks"))
        for run in commands:
            result = subprocess.run(run, capture_output=True, text=True, errors="replace", preexec_fn=limiter(cpu_limit))
            if result.returncode:
                print(f"failed: {pdf}\n{(result.stderr or result.stdout).strip()[-2000:]}", file=sys.stderr, flush=True)
                return False
        for archive in out.glob("*.zip"):
            with zipfile.ZipFile(archive) as files:
                files.extractall(out)
        markdown = sorted(out.rglob("*.md"))
        if not markdown:
            print(f"failed: no Markdown for {pdf}", file=sys.stderr, flush=True)
            return False
        try:
            assets = publish_output(markdown[0], dest_md, pdf, {
                "engine": ENGINES[quality], "quality": quality,
                "force_ocr": force_ocr, "disable_ocr": disable_ocr, "format": form,
            }, block_reader(quality, out) if form != "markdown" else None)
        except (OSError, ValueError, KeyError, StopIteration) as error:
            print(f"failed: {pdf}: {error}", file=sys.stderr, flush=True)
            return False
    print(f"ok: {pdf} -> {dest_md} ({assets} assets, {time.monotonic() - started:.1f}s)", flush=True)
    return True


def convert_all(pending: list[tuple[Path, Path]], quality: str, may_go_lighter: bool, cpu_limit: int,
                force_ocr: bool, disable_ocr: bool, form: str = "markdown") -> bool:
    """Converts one file after another. `pending` has each PDF with its Markdown."""
    success = True
    for pdf, dest_md in pending:
        done = convert(pdf, dest_md, quality, cpu_limit, force_ocr, disable_ocr, form)
        if not done and may_go_lighter and quality != "light":
            print(f"again with less memory: {pdf}", flush=True)
            done = convert(pdf, dest_md, "light", cpu_limit, force_ocr, disable_ocr, form)
        success = done and success
    return success
