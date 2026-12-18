#!/usr/bin/env python3
"""Where does Marker 2 spend its time? cProfile one in-process run, grouped by library.

  uv run --no-project --python 3.12 --with marker-pdf==2.2.1 bench/profile_marker2.py <pdf-dir> [mode]

Reports process start-up/import time, model load time and conversion time, and splits
conversion time into ONNX Runtime inference, PDFium/pdftext, image work and Python glue.
"""

from __future__ import annotations

import cProfile
import pstats
import sys
import time
from collections import defaultdict
from pathlib import Path

T0 = time.perf_counter()
from marker.config.parser import ConfigParser  # noqa: E402
from marker.models import create_model_dict  # noqa: E402
from marker.output import text_from_rendered  # noqa: E402

GROUPS = [  # first match wins; matched against the profiled function's file and name
    ("onnxruntime inference", ("onnxruntime",)),
    ("pdfium / pdftext", ("pypdfium2", "pdftext")),
    ("image ops (PIL, OpenCV, numpy)", ("PIL", "cv2", "numpy")),
    ("indra pre/post-processing (Python)", ("indra",)),
    ("marker / surya (Python)", ("marker", "surya")),
]


def main() -> None:
    pdfs = sorted(Path(sys.argv[1]).rglob("*.pdf"))
    mode = sys.argv[2] if len(sys.argv) > 2 else "fast"
    imported = time.perf_counter()
    models = create_model_dict(load_indra=True, no_server=mode in ("fast", "no_ocr"))
    parser = ConfigParser({"output_format": "markdown", "mode": mode, "disable_tqdm": True})
    converter = parser.get_converter_cls()(config=parser.generate_config_dict(), artifact_dict=models,
                                           processor_list=parser.get_processors(), renderer=parser.get_renderer())
    loaded = time.perf_counter()
    profile = cProfile.Profile()
    profile.enable()
    for pdf in pdfs:
        text_from_rendered(converter(str(pdf)))
    profile.disable()
    done = time.perf_counter()

    stats = pstats.Stats(profile)
    totals: dict[str, float] = defaultdict(float)
    for (filename, _, name), (_, _, tottime, _, _) in stats.stats.items():
        where = f"{filename}:{name}"
        group = next((g for g, keys in GROUPS if any(k in where for k in keys)), None)
        if group is None:
            group = "C builtins (mostly ORT/pdfium calls made from Python)" if filename == "~" else "other Python"
        totals[group] += tottime
    convert = done - loaded
    print(f"pages: {len(pdfs)}  mode: {mode}")
    print(f"import: {imported - T0:.2f}s  model load: {loaded - imported:.2f}s  convert: {convert:.2f}s "
          f"({convert / max(len(pdfs), 1):.3f}s/page, profiled)")
    profiled = sum(totals.values())
    for group, seconds in sorted(totals.items(), key=lambda kv: -kv[1]):
        print(f"  {group:55s} {seconds:7.2f}s  {100 * seconds / profiled:5.1f}%")
    print("\ntop 15 functions by own time:")
    stats.sort_stats("tottime").print_stats(15)


if __name__ == "__main__":
    main()
