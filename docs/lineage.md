# What this skill is built from

> This is about `--quality python`. The other qualities run
> [marker-rs](https://github.com/hashimkarim/marker-rs) and
> [mineru-rs](https://github.com/hashimkarim/mineru-rs), whose `docs/PORT.md` and
> `THIRD_PARTY.md` say what they are built from.

The skill is a thin wrapper. All of the recognition work is done by
[Marker](https://github.com/datalab-to/marker) and the
[Surya](https://github.com/datalab-to/surya) models underneath it, both by
Datalab. This page records what Marker does, what the wrapper changes, and
the licences involved. The facts come from the installed packages' metadata
and source (`uvx --from marker-pdf==1.10.1 --with six python -c ...`), not
from secondary summaries.

## What runs

`scripts/convert.py` runs `marker-pdf==1.10.1` in an isolated `uvx`
environment. One worker process loads the models once and converts the
PDFs one after another (`scripts/marker_batch_sequential.py`). Marker 1.10.1
converts each PDF in this order:

1. **Text layer.** `pdftext` (on `pypdfium2`/PDFium) reads the embedded
   characters and lines.
2. **Layout.** Surya's layout model labels page regions: text, headings,
   tables, figures, equations, captions, headers and footers.
3. **Lines and OCR decision.** Surya's text detector finds lines, and an
   OCR-error model judges whether the embedded text is usable. Pages or
   blocks that are missing text or have bad text are queued for OCR.
4. **OCR.** Surya's recognition model (a decoder-only "foundation" model)
   reads the queued lines. It also turns inline math into LaTeX.
5. **Processors.** Rule-based passes fix reading order, merge lines and
   detect lists, code, footnotes and section headers. Equations go through
   the recognition model, and tables through Surya's table-recognition model.
   The `LLM*` processors are skipped because the wrapper never sets
   `use_llm`.
6. **Render.** Marker renders Markdown and extracts the images.

On first use, Marker downloads five model checkpoints from
`models.datalab.to` into `~/.cache/datalab/models`, about 3.3 GB in total:
`layout/2025_09_23`, `text_recognition/2025_09_23`,
`text_detection/2025_05_07`, `ocr_error_detection/2025_02_18` and
`table_recognition/2025_02_18`. The Python environment, mostly PyTorch and
CUDA libraries, adds about 5.9 GB more (`bench/run.py` measures this).

## What the wrapper changes

| Setting | Marker default | Wrapper |
| --- | --- | --- |
| `layout_batch_size`, `detection_batch_size`, `recognition_batch_size`, `equation_batch_size` | Surya's per-device defaults (recognition: 256 on CUDA, 32 on CPU) | 16 on a CUDA GPU with at least 7 GiB, otherwise 1 (`--batch-size`) |
| `ocr_error_batch_size`, `table_rec_batch_size` | per-device defaults | unchanged; 1 with `--minimum-memory` |
| `disable_multiprocessing` | off | on |
| `force_ocr`, `disable_ocr` | off | off unless asked |
| `use_llm` | off | off |
| CUDA out-of-memory | error | one retry with every batch at 1 |
| Model reuse | one model load per `marker` process | one load per 10 PDFs (`--reload-models-every`) |
| `PYTORCH_CUDA_ALLOC_CONF` | unset | `expandable_segments:True` unless already set |
| `UV_OFFLINE` | unset | `true` after the first environment check, so the worker reuses the resolved environment |
| Extra package | — | `six`, which Marker imports but does not declare |

Everything after Marker's output is the wrapper's own: copying only the
images the Markdown references into `<name>_assets/`, two small Markdown
cleanups (an escaped-superscript pattern and duplicated table separator
rows), rollback-safe replacement of existing output, and the
`<name>.source.json` provenance record.

Batch sizes change speed and memory use, not which stages run. The
benchmark (`bench/RESULTS.md`) measured batch 16 against 1 before the
default changed.

## Licences

| Component | Version | Licence |
| --- | --- | --- |
| This skill (wrapper, docs, tests) | — | MIT |
| marker-pdf | 1.10.1 | GPL-3.0-or-later |
| surya-ocr | 0.17.1 | GPL-3.0-or-later |
| Marker/Surya model weights | 2025 checkpoints above | modified AI Pubs Open RAIL-M: free for research, personal use and organisations under $2M funding or revenue; otherwise a commercial licence from Datalab (Marker 1.10.1 README) |
| pdftext | 0.6.3 | Apache-2.0 |
| pypdfium2 / PDFium | 4.30.0 | Apache-2.0 or BSD-3-Clause, plus PDFium's third-party notices |
| PyTorch | 2.16.0 | BSD-style (Apache-2.0, BSD, MIT and others) |
| transformers | 4.57.6 | Apache-2.0 |

The wrapper does not copy or link Marker's code. It runs Marker as a
separate program that `uvx` installs at run time, so the MIT licence covers
only this repository. Whoever runs a conversion is using Marker under the
GPL and the weights under their RAIL-M terms, and has to check the weights'
revenue threshold for commercial use.

Marker 2.x (2.2.1 as of December 2026) moved its code and Surya to
Apache-2.0. Its weights are still under the modified RAIL-M licence, with
the threshold raised to $5M (Marker 2.2.1 README).

## Upstream history

- **Marker** is Datalab's document-conversion pipeline. In 1.10.1 every
  model it runs is a Surya model.
- **Surya** is Datalab's OCR and layout model family. In 0.17 its
  recognition model is a Qwen2-style decoder (`surya/common/surya/decoder`
  in the installed package). Surya 0.24, used by Marker 2.x, adds a small
  VLM behind an inference server, and ships its fast layout and line-OCR
  models as ONNX ("Indra").
- **This repository** started as the PDF step in
  [thesis-skills](https://github.com/hashimkarim/thesis-skills) and was
  split out in December 2026.
