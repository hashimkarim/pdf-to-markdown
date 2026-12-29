# Would a Rust version be better?

> Written on 26 December 2026 about the pipeline of that time, Marker 1.10.1 (now
> `--quality python`). Since then Marker 2 and MinerU have full Rust ports, and the
> skill uses them: the gain came from their smaller models as much as from Rust.
> See [../bench/RESULTS.md](../bench/RESULTS.md).

Short answer: no. Rewriting this wrapper in Rust would buy almost nothing,
because the time goes into model inference. A Rust engine built on
Datalab's small ONNX models ("Indra", the models behind Marker 2's `fast`
mode) already exists as an open-source crate. It is much smaller to install and
uses 20–50% less CPU time than the Python version, but given the same
cores it finishes a document only about 10% sooner. It scored 59.0 on the
olmOCR-Bench sample against 71.5 for the current skill, and it extracts no
figures. Measurements
are below; every number names the command that produced it. The machine is
shared and was busy during the runs, so the timings carry noise. Each
comparison alternates runs and reports the minimum.

## Where the time goes today

**The current skill (Marker 1.10.1).** Nearly all conversion time is
PyTorch inference in Surya's models. A stack sample taken during a GPU run
(`uvx py-spy dump --pid <worker>`) sat in Surya's autoregressive decoder
(`FoundationPredictor.decode`), called from Marker's `OcrBuilder`. On ten
olmOCR-Bench pages, four of the five arXiv pages took 20–49 s each, mostly decoding
equations and OCR lines (`bench/run.py skill-batch{16,64} <dir>`, see
`bench/RESULTS.md`). The wrapper's own code does no model work: it
handles arguments, copies files and computes one checksum per PDF.
**A Rust wrapper around the same models changes none of this.** Porting the
Surya decoder itself to `candle` or `ort` would be a model-porting project.
It would also still need a GPU for usable speed.

**Marker 2.2.1 `fast` (ONNX, CPU).** One profiled run over ten pages
(`uv run ... bench/profile_marker2.py <dir> fast`):

| Share of conversion time | |
| --- | --- |
| ONNX Runtime inference | 47% |
| PDFium / pdftext | 18% |
| C calls made from Python (ORT/PDFium) | 12% |
| Indra pre/post-processing in Python | 12% |
| Image work (PIL, OpenCV, NumPy) | 7% |
| Other Python | 4% |

Import took 2–8 s, model load 0.6 s, and conversion about 1 s per page.
This pipeline is the only one where a language change could matter: about
a quarter to a third of the time is Python code around the models, and the
start-up is all Python.

## What Rust actually buys, measured

[oar-ocr](https://github.com/greatv/oar-ocr) 0.12.0 (Apache-2.0) contains a
Rust port of Indra OCR on `ort`. It reproduces `indra-ocr` 1.1.2 with the
v1.1.0 models. That makes a like-for-like comparison possible: the same
models and the same pipeline in Python and in Rust, on CPU, 200 dpi, OCR
mode. Both were pinned to the same four cores with `taskset` and allowed to
use all four: Rust through ONNX Runtime's threads with one page worker,
Python through `--cores 4` page parallelism. Five alternating runs per
document; wall time is the fastest run, CPU time is user plus system time
of that run (`bench/rust/indra_python_vs_rust.sh <oar> 5 0-3 <pdf>...`):

| Document | Python indra-ocr 1.1.2 | Rust oar-ocr 0.12.0 |
| --- | --- | --- |
| ResNet paper, 12 pages | 6.7 s wall (median 11.0 s), 25.1 s CPU, 709 MB | 6.2 s wall (median 9.3 s), 19.9 s CPU, 644 MB |
| Scanned NACA report, 12 pages | 5.6 s wall (median 8.5 s), 19.8 s CPU, 536 MB | 5.1 s wall (median 8.4 s), 10.3 s CPU, 479 MB |

**Same cores, nearly the same wall time; less CPU in Rust.** Rust finishes
about 10% sooner and spends 20–50% less CPU time, so it would pull ahead
when many documents compete for the cores. An earlier run of this script
limited Python to one core (`--cores 1`) while Rust used four; that made
Rust look 2–3× faster, which was parallelism, not language. The machine
was busy (load around 30), so the medians are noisy.

The two outputs are 99% identical on the paper and 85% on the scan, by
character-level similarity of the normalised Markdown (`difflib`). The
Rust port documents two deliberate fixes, to line boxes and table cells.

On the 210-page olmOCR-Bench sample, run end to end with its math model
(`bench/run.py oar-indra-math olmocr --device cpu`), oar-ocr scored
59.0 ± 2.3, against 65.7 for Marker 2 `fast` and 71.5 for the current
skill (`bench/score.py`). It was also not faster end to end there: 283 s
against 177 s for Marker 2 `fast`, which reads the text layer where one
exists instead of OCRing every page. The two runs were made at different
machine loads.

The Rust binary is one 80 MB file with ONNX Runtime linked in statically
(`cargo build --release -p oar-ocr-cli`, 3 min 46 s), plus 98 MB of model
files. No Python, no uv. For comparison, the current skill needs Python,
uv, a 5.9 GB environment and 3.3 GB of weights.

## What a Rust version would and would not get you

Better:

- **Less CPU per page**, 20–50% less on the Indra OCR path, though only
  about 10% less wall time per document on the same cores.
- **One self-contained binary** of about 80 MB plus about 100 MB of
  weights, against Python plus uv plus 9 GB today. This is the strongest
  argument.
- **Lower memory**, about 15% less peak RAM than the same pipeline in
  Python.

Not better, or worse:

- **Accuracy is set by the models, not the language.** The existing Rust
  Indra engine scored 59.0 on the olmOCR-Bench sample: 46.1 on arXiv
  equations and 2.0 on scanned math, against 70.9 and 60.9 for the current
  skill. Marker 2 `fast`, built on the same models, scored 65.7, and its
  layout model found no figures in the ResNet paper (`bench/RESULTS.md`).
- **The missing pieces are the hard part.** oar-ocr has no PDF text-layer
  path, which is what makes born-digital pages fast and exact. It has
  none of Marker's block processors or Markdown renderer, and no image
  extraction. Indra's Python reference is about 9,100 lines, and Marker's
  processors and renderer are more on top.
- **The licence does not change.** The Indra weights are under Datalab's
  modified OpenRAIL-M licence: no use by organisations over $5M in
  revenue or funding, except for personal or research use, and no use in
  products that compete with Datalab. Only the `indra-tiny` checkpoint,
  which has no math model, is Apache-2.0.
- **The GPU path gains nothing.** The accurate engines (Marker 1.10.1,
  Marker 2 `balanced`/`vllm`, MinerU's VLM tier) spend their time in large
  model inference that is already native code.

## Rust building blocks (December 2026)

From crates.io and the projects' READMEs. Speed claims are the vendors'
own unless measured above.

- **PDF:** `pdfium-render` 0.9.7 (MIT/Apache-2.0) binds PDFium for
  rendering and per-character text boxes, the same calls Indra's text layer
  uses. `hayro` 0.10 is a pure-Rust renderer (Apache/MIT); oar-ocr renders
  with it. `lopdf` 0.48 and `pdf` 0.10 parse but do not render.
  `pdf-extract` 0.12 does plain text only. `oxidize-pdf` 5.9 parses and
  chunks but does not render. `mupdf` 0.8 bindings are AGPL-3.0.
- **Inference:** `ort` 2.0.0-rc.15 (ONNX Runtime 1.31, still a release
  candidate) has CPU, CUDA, TensorRT, CoreML and DirectML providers.
  `candle` 0.11 has TrOCR and PaddleOCR-VL examples. `tract` (pure Rust)
  and `burn` 0.22 have ONNX import. All 21 Indra model files inspected use
  only standard `ai.onnx` operators, opset 17 (opset 21 with INT4 weights
  in `indra-tiny`), so they should load in `ort`. That was confirmed in
  practice only through oar-ocr.
- **Existing converters:** `oar-ocr` (above). `docling.rs` 2.114 (MIT) is
  a Rust port of Docling with a Marker-compatible Python API.
  `xberg`/`kreuzberg` (MIT) is a Rust core with layout, table and OCR
  models. `liteparse` (Apache-2.0) is a Rust core on PDFium.
  `pdf-inspector` (MIT) and `unpdf` (MIT) are heuristic converters
  without OCR models. `ocrs` 0.14 is Latin-only and an early preview.
  Only oar-ocr was benchmarked here.

## Recommendation

Don't rewrite the wrapper in Rust: its cost is noise beside model
inference. A Rust engine is worth building only if the goal becomes "a
single small binary for CPU-only machines" and the accuracy of Marker 2
`fast` is acceptable for that use. In that case, build on oar-ocr and add
a PDFium text-layer path, Markdown structure and image extraction, rather
than starting from scratch. Then measure it with `bench/` against the
Python numbers before claiming parity.
