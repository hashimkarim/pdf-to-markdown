"""Convert with mineru-rs or marker-rs: small programs that need no Python packages."""

from __future__ import annotations

import ctypes
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.request
import zipfile

import blocks
from output_utils import publish_output, without_styles

GITHUB = "https://github.com/hashimkarim"
MINERU = f"{GITHUB}/mineru-rs/releases/download/v4.5.6"
MARKER = f"{GITHUB}/marker-rs/releases/download/v2.2.1-3"
# The same program for more systems. Its output on Linux did not change.
MINERU_2 = f"{MINERU}-2"
# (system, machine) -> quality -> archive and its SHA-256. Systems that are not
# here use the Python pipeline.
PACKAGES = {
    ("Linux", "x86_64"): {
        "light": (f"{MARKER}/marker-rs-linux-x64.tar.gz", "4a555a4cf3f9bddbddf515833a1145b7f05fc3dabdd592623b4d8391cff669f3"),
        "standard": (f"{MINERU}/mineru-rs-linux-x64-cpu.tar.gz", "4a10cba7940b47edb93a90fa1763a6e4c394d6d7b8b6ee30a19bde5497036549"),
        "best": (f"{MINERU}/mineru-rs-linux-x64.tar.gz", "247167624cacd0507136968840d8b6688dafa6c8d703db4cc93bf952faf085dd"),
        "scans": (f"{MINERU}-3/mineru-rs-linux-x64.tar.gz", "acbc0148f1d513730c80246aa4efe5fe9508897efb1ef52f2b39a5a3dfd2b195"),
    },
    # Without `best` and `scans`: they run only on the processor there, which takes over a minute for a page.
    ("Darwin", "arm64"): {
        "light": (f"{MARKER}/marker-rs-macos-arm64.tar.gz", "c786cd67624ac098cb755141be12f56143bc5a4ed33785b56a0c0410110e0682"),
        "standard": (f"{MINERU_2}/mineru-rs-macos-arm64.tar.gz", "a1dd5d420802cafff0da27c8b9df6ecc9d52dbf47739e8da20f32c8a1670c5f0"),
    },
    ("Windows", "AMD64"): {
        "light": (f"{MARKER}/marker-rs-windows-x64.zip", "78688b1d467735d8428f86ce445bc64135f33d9e3f3118b35f33b6d29d8c1f0d"),
        "standard": (f"{MINERU_2}/mineru-rs-windows-x64.zip", "595d6a895a8754e2bd5ffcac635880ad29610e543e09ac47d21eb8ac83dccca5"),
    },
}
ENGINES = {"light": "marker-rs 2.2.1 fast, read_formulas", "standard": "mineru-rs 4.5.6 basic", "best": "mineru-rs 4.5.6 standard",
           "scans": "mineru-rs 4.5.6 paddle"}
TIERS = {"standard": "basic", "best": "standard", "scans": "paddle"}
# `standard` took up to 4.5 GB on four cores (docs/PORT.md of mineru-rs), `light` 3.0.
STANDARD_FREE_GIB = 5
STANDARD_THREADS = 4


def packages() -> dict[str, tuple[str, str]]:
    return PACKAGES.get((platform.system(), platform.machine()), {})


class _MemoryStatus(ctypes.Structure):
    """MEMORYSTATUSEX of Windows."""
    _fields_ = [("length", ctypes.c_uint32), ("load", ctypes.c_uint32),
                *((name, ctypes.c_uint64) for name in ("total", "available", "total_page", "available_page",
                                                       "total_virtual", "available_virtual", "extended"))]


def vm_stat_bytes(text: str) -> int:
    """What macOS can give without swapping: free pages, copies of files and what its owner has given up."""
    size = int(re.search(r"page size of (\d+)", text)[1])
    return size * sum(int(re.search(rf"{name}:\s+(\d+)", text)[1])
                      for name in ("Pages free", "File-backed pages", "Pages purgeable"))


def free_gib() -> float:
    """Memory that can be had without swapping; 0 if the system does not say."""
    try:
        if sys.platform == "win32":
            status = _MemoryStatus(length=ctypes.sizeof(_MemoryStatus))
            return status.available / 2**30 if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)) else 0
        if sys.platform == "darwin":
            return vm_stat_bytes(subprocess.run(["vm_stat"], capture_output=True, text=True).stdout) / 2**30
        for line in Path("/proc/meminfo").read_text().splitlines():
            if line.startswith("MemAvailable:"):
                return int(line.split()[1]) / 2**20
    except (OSError, TypeError):  # TypeError: vm_stat says it in another way
        pass
    return 0


def usable_processors() -> list[int]:
    if hasattr(os, "sched_getaffinity"):
        return sorted(os.sched_getaffinity(0))
    return list(range(os.cpu_count() or 1))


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
    if sys.platform == "win32":  # it numbers the threads of a core one after the other
        return str(processor // 2)
    try:
        return Path(f"/sys/devices/system/cpu/cpu{processor}/topology/thread_siblings_list").read_text()
    except OSError:
        return str(processor)


def keep_to(kept: list[int]) -> None:
    """Limits this process on Windows, and with it all that it starts."""
    kernel = ctypes.windll.kernel32
    kernel.GetCurrentProcess.restype = ctypes.c_void_p
    kernel.SetProcessAffinityMask.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
    if not kernel.SetProcessAffinityMask(kernel.GetCurrentProcess(), sum(1 << processor for processor in kept)):
        print("the limit of the processor could not be set", file=sys.stderr, flush=True)


def limiter(percent: int) -> dict:
    """How to start a program so that it keeps to its processors and lets others go first."""
    kept = share(usable_processors(), core_of, percent)
    if sys.platform == "win32":
        keep_to([processor for processor in kept if processor < 64])  # more are in groups that a mask cannot name
        return {"creationflags": subprocess.BELOW_NORMAL_PRIORITY_CLASS}

    def limit() -> None:
        if hasattr(os, "sched_setaffinity"):  # macOS has no such limit
            os.sched_setaffinity(0, kept)
        os.nice(10)

    return {"preexec_fn": limit}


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
            archive = Path(temporary) / url.rsplit("/", 1)[1]
            print(f"download: {url}", flush=True)
            digest = hashlib.sha256()
            with urllib.request.urlopen(url, timeout=60) as response, archive.open("wb") as out:
                while block := response.read(1 << 20):
                    digest.update(block)
                    out.write(block)
            if digest.hexdigest() != checksum:
                raise ValueError(f"checksum of {url} is wrong; nothing was installed")
            unpacked = Path(temporary) / "unpacked"
            # Trusted: the checksum is pinned.
            if archive.suffix == ".zip":
                with zipfile.ZipFile(archive) as files:
                    files.extractall(unpacked)
            else:
                with tarfile.open(archive) as tar:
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
            output_format: str = "markdown", cpu_limit: int = 100) -> list[str]:
    if quality == "light":
        return [str(programs / "marker_single"), str(pdf), "--output_dir", str(out), "--disable_tqdm",
                "--mode", "no_ocr" if disable_ocr else "fast",
                "--extract_figures", "--read_formulas", "--output_format", output_format,
                *(["--force_ocr"] if force_ocr else []),
                # On other systems the limiter does it.
                *(["--cpu_limit", str(cpu_limit)] if sys.platform == "darwin" else [])]
    return [str(programs / "mineru-kit"), "parse", str(pdf), "--tier", TIERS[quality],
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
        commands = [command(quality, programs, pdf, out, force_ocr, disable_ocr, cpu_limit=cpu_limit)]
        if quality == "light" and form != "markdown":  # marker-rs writes one format at a time
            commands.append(command(quality, programs, pdf, out / "chunks", force_ocr, disable_ocr, "chunks", cpu_limit))
        limits = limiter(cpu_limit)
        for run in commands:
            result = subprocess.run(run, capture_output=True, encoding="utf-8", errors="replace", **limits)
            if quality in ("best", "scans") and result.returncode < 0:  # drivers of graphics cards crash now and then
                print(f"again after a crash (signal {-result.returncode}): {pdf}", flush=True)
                result = subprocess.run(run, capture_output=True, encoding="utf-8", errors="replace", **limits)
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
        if quality == "scans":
            markdown[0].write_text(without_styles(markdown[0].read_text(encoding="utf-8")), encoding="utf-8")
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
