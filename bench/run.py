#!/usr/bin/env python3
"""Run one converter over one corpus and record time, memory and output.

  python3 bench/run.py <converter> <corpus> [--device cpu|gpu]

corpus is "olmocr" ($BENCH_DIR/olmocr/pdfs) or "docs" ($BENCH_DIR/docs).
Results go to $BENCH_DIR/runs/<corpus>/<converter>-<device>/ (outputs,
timings.jsonl, run.json). Every converter runs in its own pinned uv
environment, one at a time, with its models loaded once per run.
Stdlib only, Linux only (memory sampling reads /proc).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

from olmocr_sample import bench_dir

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
SKILL = REPO / "skills" / "convert-pdfs-to-markdown" / "scripts" / "convert.py"
PY = "3.12"
HOME = Path.home()
CACHE = Path(os.environ.get("XDG_CACHE_HOME") or HOME / ".cache")
HUB = Path(os.environ.get("HF_HUB_CACHE") or Path(os.environ.get("HF_HOME") or CACHE / "huggingface") / "hub")


def uv(*packages: str) -> list[str]:
    cmd = ["uv", "run", "--no-project", "--python", PY]
    for package in packages:
        cmd += ["--with", package]
    return cmd


SKILL_ENV = ["uvx", "--from", "marker-pdf==1.10.1", "--with", "six"]
MARKER2 = uv("marker-pdf==2.2.1")
# env: prefix that runs a command in the converter's pinned environment
# script: adapter in converters/ (else argv); vars: extra environment; caches: model weights on disk
CONVERTERS: dict[str, dict] = {
    "skill": {"env": SKILL_ENV, "argv": ["python3", str(SKILL), "{input}", "--output-dir", "{output}", "--quality", "python"],
              "caches": [CACHE / "datalab/models"]},
    "skill-force-ocr-batch16": {"env": SKILL_ENV, "argv": ["python3", str(SKILL), "{input}", "--output-dir", "{output}", "--quality", "python", "--force-ocr", "--batch-size", "16"],
                        "caches": [CACHE / "datalab/models"]},
    **{f"skill-batch{n}": {"env": SKILL_ENV, "argv": ["python3", str(SKILL), "{input}", "--output-dir", "{output}", "--quality", "python", "--batch-size", str(n)],
                           "caches": [CACHE / "datalab/models"]} for n in (4, 16, 64)},
    # Surya's own torch.compile + static KV cache switch, off by default upstream
    "skill-batch16-compile": {"env": SKILL_ENV, "argv": ["python3", str(SKILL), "{input}", "--output-dir", "{output}", "--quality", "python", "--batch-size", "16"],
                              "vars": {"COMPILE_FOUNDATION": "true"}, "caches": [CACHE / "datalab/models"]},
    # The small Rust programs that the skill downloads, with its own limit of half the processor
    **{f"skill-{q}": {"env": [], "argv": ["python3", str(SKILL), "{input}", "--output-dir", "{output}", "--quality", q],
                      "caches": [CACHE / "convert-pdfs-to-markdown", HOME / ".mineru"]} for q in ("light", "standard")},
    "marker2-no_ocr": {"env": MARKER2, "script": "marker2.py", "vars": {"MARKER_MODE": "no_ocr"}, "caches": [HUB / "models--datalab-to--indra-ocr"]},
    "marker2-fast": {"env": MARKER2, "script": "marker2.py", "vars": {"MARKER_MODE": "fast"}, "caches": [HUB / "models--datalab-to--indra-ocr"]},
    "marker2-fast-math": {"env": MARKER2, "script": "marker2.py", "vars": {"MARKER_MODE": "fast", "MARKER_CONFIG": '{"ocr_inline_math": true}'},
                          "caches": [HUB / "models--datalab-to--indra-ocr"]},
    # No NVIDIA container runtime here, so Surya's VLM runs on llama.cpp (Vulkan, NVIDIA device) instead of vLLM
    "marker2-balanced-vulkan": {"env": MARKER2, "script": "marker2.py",
                                "vars": {"MARKER_MODE": "balanced", "SURYA_INFERENCE_BACKEND": "llamacpp", "LLAMA_CPP_EXTRA_ARGS": "--device Vulkan1"},
                                "caches": [HUB / "models--datalab-to--indra-ocr", HUB / "models--datalab-to--surya-ocr-2.5-gguf"]},
    "markitdown": {"env": uv("markitdown[pdf]==0.1.10"), "script": "markitdown_conv.py", "caches": []},
    "pymupdf4llm": {"env": uv("pymupdf4llm==2.3"), "script": "pymupdf4llm_conv.py", "caches": []},
    # onnxruntime lets Docling's automatic OCR choice use RapidOCR's ONNX models; its PyTorch weights do not load on torch 2.16
    "docling": {"env": uv("docling==2.159.1", "onnxruntime==1.32.0"), "script": "docling_conv.py", "caches": [HUB / "models--docling-project--*", HUB / "models--ds4sd--*", HOME / ".EasyOCR"]},
    "mineru-basic": {"env": uv("mineru==4.4.6"), "script": "mineru_conv.py", "vars": {"MINERU_TIER": "basic"}, "caches": [HUB / "models--opendatalab--*", CACHE / "mineru", HOME / ".mineru"]},
    # Rust port of Indra OCR (oar-ocr 0.12.0); OAR_BIN and OAR_MODELS point at the built binary and the v1.1.0 models
    "oar-indra-math": {"env": [], "argv": ["python3", str(HERE / "converters" / "oar_indra.py"), "--input-dir", "{input}", "--output-dir", "{output}"],
                       "binary": "OAR_BIN", "caches": [], "vars": {"OAR_MATH": "1"}},
    "mineru-standard": {"env": uv("mineru==4.4.6"), "script": "mineru_conv.py", "vars": {"MINERU_TIER": "standard"}, "caches": [HUB / "models--opendatalab--*", CACHE / "mineru", HOME / ".mineru"]},
    "fork": {"env": [*uv("pyyaml"), "--with-requirements", "{fork}/requirements.txt"], "script": "fork_conv.py", "caches": [HUB / "models--nlpconnect--vit-gpt2-image-captioning"]},
}


def tree_pids(root: int) -> list[int]:
    children: dict[int, list[int]] = {}
    for entry in os.listdir("/proc"):
        if entry.isdigit():
            try:
                stat = Path(f"/proc/{entry}/stat").read_text()
                ppid = int(stat.rsplit(")", 1)[1].split()[1])
                children.setdefault(ppid, []).append(int(entry))
            except (OSError, ValueError, IndexError):
                pass
    out, stack = [], [root]
    while stack:
        pid = stack.pop()
        out.append(pid)
        stack.extend(children.get(pid, []))
    return out


def rss_mb(pids: list[int]) -> float:
    """Resident plus swapped-out memory: on a machine under memory pressure RSS alone undercounts."""
    total = 0
    for pid in pids:
        try:
            for line in Path(f"/proc/{pid}/status").read_text().splitlines():
                if line.startswith(("VmRSS:", "VmSwap:")):
                    total += int(line.split()[1])
        except OSError:
            pass
    return total / 1024


def gpu_used_mb() -> float | None:
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=10).stdout
        return float(out.split()[0])
    except (OSError, ValueError, IndexError, subprocess.TimeoutExpired):
        return None


class Sampler(threading.Thread):
    """Peak RSS of the whole process tree, and peak device memory above the idle baseline."""

    def __init__(self, pid: int, gpu: bool):
        super().__init__(daemon=True)
        self.pid = pid
        self.peak_rss = 0.0
        self.base_gpu = gpu_used_mb() if gpu else None
        self.peak_gpu = 0.0
        self.stop = threading.Event()

    def run(self) -> None:
        tick = 0
        while not self.stop.is_set():
            self.peak_rss = max(self.peak_rss, rss_mb(tree_pids(self.pid)))
            if self.base_gpu is not None and tick % 4 == 0:
                used = gpu_used_mb()
                if used is not None:
                    self.peak_gpu = max(self.peak_gpu, used - self.base_gpu)
            tick += 1
            self.stop.wait(0.25)


def environment(env_cmd: list[str]) -> tuple[dict[str, str], float | None]:
    """Package versions and installed size (sum of every distribution's files) of the environment.

    Cached per environment command: stat-ing gigabytes of small files on a busy disk can outlast the conversion.
    """
    cache = bench_dir() / "envs" / f"{hashlib.sha256(json.dumps(env_cmd).encode()).hexdigest()[:16]}.json"
    if cache.exists():
        info = json.loads(cache.read_text())
        return info["packages"], info["mb"]
    probe = ("import importlib.metadata as m, json, os\n"
             "size = 0\n"
             "for d in m.distributions():\n"
             "    for f in d.files or []:\n"
             "        p = d.locate_file(f)\n"
             "        size += os.path.getsize(p) if os.path.isfile(p) else 0\n"
             "print(json.dumps({'mb': size / 2**20, 'packages': {d.metadata['Name']: d.version for d in m.distributions()}}))")
    result = subprocess.run([*env_cmd, "python", "-c", probe], capture_output=True, text=True, cwd=HERE)
    try:
        info = json.loads(result.stdout.strip().splitlines()[-1])
    except (IndexError, json.JSONDecodeError):
        return {}, None
    info["packages"] = dict(sorted(info["packages"].items()))
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(info) + "\n")
    return info["packages"], info["mb"]


IMAGE_RE = re.compile(r"!\[[^\]]*\]\(\s*<?([^)>\s]+)")


def count_images(md: Path) -> int:
    """Image references in the Markdown that resolve to a file or carry inline data."""
    if not md.exists():
        return 0
    count = 0
    for target in IMAGE_RE.findall(md.read_text(encoding="utf-8", errors="replace")):
        if target.startswith("data:image") or (md.parent / target.replace("%20", " ")).is_file():
            count += 1
    return count


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("converter", choices=sorted(CONVERTERS))
    parser.add_argument("corpus", help='"olmocr", "docs", or a directory of PDFs (named by its basename)')
    parser.add_argument("--device", choices=["cpu", "gpu"], default="gpu")
    parser.add_argument("--fork", type=Path, default=bench_dir() / "fork", help="checkout of the pdf-to-markdown fork")
    args = parser.parse_args()

    spec = CONVERTERS[args.converter]
    corpora = {"olmocr": bench_dir() / "olmocr" / "pdfs", "docs": bench_dir() / "docs"}
    input_dir = corpora.get(args.corpus) or Path(args.corpus).resolve()
    corpus = args.corpus if args.corpus in corpora else input_dir.name
    out = bench_dir() / "runs" / corpus / f"{args.converter}-{args.device}"
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)

    fork = args.fork.resolve()
    fill = lambda argv: [a.replace("{input}", str(input_dir)).replace("{output}", str(out)).replace("{fork}", str(fork)) for a in argv]
    env_cmd = fill(spec["env"])
    env = os.environ.copy()
    env.update(spec.get("vars", {}))
    env["PYTHONUNBUFFERED"] = "1"
    env["FORK_DIR"] = str(fork)
    env["BENCH_CORPUS"] = corpus
    if args.device == "cpu":  # hide the GPU from CUDA, PyTorch and onnxruntime alike
        env["CUDA_VISIBLE_DEVICES"] = ""
        env["TORCH_DEVICE"] = "cpu"
        env["MINERU_DEVICE_MODE"] = "cpu"
        env["MINERU_MODEL_ONNX_DEVICE"] = "cpu"  # else MinerU's ONNX models use WebGPU over Vulkan, which ignores CUDA_VISIBLE_DEVICES
        env["MINERU_LLAMA_CPP_BACKEND"] = "cpu"
    if "script" in spec:
        argv = [*env_cmd, "python", str(HERE / "converters" / spec["script"]),
                "--input-dir", str(input_dir), "--output-dir", str(out)]
    else:
        argv = fill(spec["argv"])

    print("$", " ".join(argv), flush=True)
    log = (out / "log.txt").open("w")
    load_before = os.getloadavg()[0]
    started = time.perf_counter()
    process = subprocess.Popen(argv, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, cwd=HERE)
    sampler = Sampler(process.pid, gpu=args.device == "gpu")
    sampler.start()
    ok_lines = []
    for line in process.stdout:
        log.write(line)
        if line.startswith(("ok", "failed", "[", "Traceback")):
            print(line.rstrip(), flush=True)
        if line.startswith(("ok:", "ok-minimum-memory:")):
            ok_lines.append(line)
    returncode = process.wait()
    wall = time.perf_counter() - started
    sampler.stop.set()
    sampler.join()
    log.close()

    timings = out / "timings.jsonl"
    if not timings.exists():  # the skill's wrapper reports per-file times on its "ok:" lines
        with timings.open("w") as stream:
            for line in ok_lines:
                match = re.search(r": (.+?) -> (.+?) \((\d+) assets, ([\d.]+)s\)", line)
                if match:
                    rel = Path(match.group(2)).relative_to(out).with_suffix(".pdf").as_posix()
                    stream.write(json.dumps({"pdf": rel, "seconds": float(match.group(4)),
                                             "images": int(match.group(3)), "error": None}) + "\n")
    records = [json.loads(line) for line in timings.read_text().splitlines() if line.strip()]
    files = [r for r in records if "pdf" in r]
    expected = sorted(p.relative_to(input_dir).as_posix() for p in input_dir.rglob("*.pdf"))
    chars = {}
    for pdf in expected:
        md = (out / pdf).with_suffix(".md")
        chars[pdf] = len(md.read_text(encoding="utf-8", errors="replace").strip()) if md.exists() else 0
    errored = {r["pdf"] for r in files if r.get("error")}
    produced = {pdf for pdf in expected if chars[pdf] > 0 and pdf not in errored}  # empty output is a failure
    if "binary" in spec:  # a native program: its install size is the binary, plus models listed separately
        packages, env_mb = {}, Path(env[spec["binary"]]).stat().st_size / 2**20
        caches = {"models": round(int(subprocess.run(["du", "-skL", env["OAR_MODELS"]], capture_output=True, text=True).stdout.split()[0]) / 1024)}
    else:
        packages, env_mb = environment(env_cmd) if env_cmd else ({}, None)
        caches = {}
    for pattern in spec["caches"]:  # model weights on disk after the run, symlinks followed
        for path in sorted(Path(pattern.parent).glob(pattern.name)) if pattern.parent.exists() else []:
            kb = subprocess.run(["du", "-skL", str(path)], capture_output=True, text=True).stdout.split()[0]
            caches[path.name] = round(int(kb) / 1024)
    summary = {
        "converter": args.converter, "corpus": corpus, "device": args.device,
        "returncode": returncode, "wall_seconds": round(wall, 2),
        "setup_seconds": next((r["setup_seconds"] for r in records if "setup_seconds" in r), None),
        "convert_seconds": round(sum(r["seconds"] for r in files), 2),
        "files_expected": len(expected), "files_ok": len(produced),
        "failed": sorted(set(expected) - produced),
        "images": sum(count_images((out / pdf).with_suffix(".md")) for pdf in expected),
        "peak_rss_mb": round(sampler.peak_rss),
        "peak_gpu_mb": round(sampler.peak_gpu) if sampler.base_gpu is not None else None,
        "env_mb": round(env_mb) if env_mb else None, "model_cache_mb": caches,
        "load_average": [round(load_before, 1), round(os.getloadavg()[0], 1)],
        "per_file": {r["pdf"]: round(r["seconds"], 3) for r in files},
        "chars": chars,
        "packages": packages,
    }
    (out / "run.json").write_text(json.dumps(summary, indent=1) + "\n")
    print(json.dumps({k: v for k, v in summary.items() if k not in ("packages", "per_file", "failed", "chars")}, indent=1))
    if summary["failed"]:
        print(f"failed: {len(summary['failed'])} files, e.g. {summary['failed'][:3]}")
    return 0 if returncode == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
