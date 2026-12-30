# PDF conversion

The bundled wrapper keeps the original PDF and creates a Markdown reading copy,
extracted images, and a provenance record. It can run from the repository or from
an installed skill folder; helpers resolve from their own location.

## What it converts with

`--quality auto`, the default, takes `standard` on Linux and Windows (x86-64) and on
macOS (Apple silicon), or `light` if less than 5 GB of memory is free or there are fewer than 4 processor threads. If
`standard` fails on a file, that file is tried with `light`. On other systems, and
if an option of the Python pipeline is given, it takes `python`.

`light`, `standard`, `best` and `scans` are programs of 47 to 74 MB from the releases of
[marker-rs](https://github.com/hashimkarim/marker-rs) and
[mineru-rs](https://github.com/hashimkarim/mineru-rs). On Linux they need glibc 2.28 or
newer. `best` and `scans` are only there for Linux, because the programs use no graphics card on
other systems.
The wrapper downloads a pinned release once, checks its SHA-256, and keeps it in
`~/.cache/pdf-to-markdown` (`CONVERT_PDFS_CACHE` changes that). The programs
download their models at the first run: 0.5 GB for `light`, 0.4 GB for `standard`,
1.6 GB for `best`, 2.2 GB for `scans`. `best` is meant for a graphics card with about
6 GB and `scans` for one with about 4 GB; without one, `best` takes over a minute for
each page. If either crashes, which drivers of graphics cards cause now and then, the
file is tried once more.

`scans` reads with PaddleOCR-VL 1.8 instead of MinerU's large model. It is better on
old scans, but reads every region of a page as a picture, also where the PDF has
good text, so a long document takes up to six times as long as with `best`.

`--cpu-limit` keeps them to a share of the processor, 50% if not given, and other
programs go first. With two threads for each core, 50% is one thread on every core.
macOS cannot limit a program: there `light` uses fewer threads, and `standard` only
lets other programs go first.

`python` runs the full pipeline of `marker-pdf==1.10.1` with `uvx`.

## Requirements

- Python 3.10+ for the wrapper.
- Network access for the first download.
- For `python`: [uv, including uvx](https://docs.astral.sh/uv/getting-started/installation/),
  on PATH, and an environment that fits the pinned Marker and PyTorch packages.

For `python`, the wrapper uses `uvx` to isolate the packages and does not install
them into your project environment. Its GPU check requires **CUDA**, not Apple MPS.
Without `--require-gpu` it allows the processor, which can be much slower. The
wrapper's tests run on Linux, macOS, and Windows; that does not show that OCR or a
GPU works on every one of them.

## Preview and convert

From a checkout of this repository:

```bash
python3 skills/pdf-to-markdown/scripts/convert.py "papers" --output-dir "reading-copies" --dry-run
python3 skills/pdf-to-markdown/scripts/convert.py "papers" --output-dir "reading-copies"
```

Input can be one or more PDF paths or directories. Quote paths with spaces.
Directory inputs preserve subdirectories. When multiple inputs would produce
the same output path, conversion fails before any package setup. Use one common
input root or separate output directories. Duplicate references to the same
source are processed once. An empty or missing input is reported as an error.

`--dry-run` does not write output, download packages, load models, or check CUDA.
An invocation whose outputs already exist also skips dependency setup.

For an installed skill, replace the repository script path with the skill's
installed location, ending in `pdf-to-markdown/scripts/convert.py`.
The assistant can resolve that location from its skill catalog. No hardcoded
checkout path is embedded in the scripts.

## Options

| Option | Purpose |
| --- | --- |
| `--quality NAME` | `auto`, `light`, `standard`, `best`, `scans` or `python` |
| `--cpu-limit PERCENT` | Most of the processor to use, default 50; not for `python` |
| `--format NAME` | `markdown`, or also `json` or `chunks` ([Formats](#formats)); not for `python` |
| `--force` | Regenerate an existing reading copy; inspect hand edits first |
| `--force-ocr` | OCR every page when the embedded character map/text is defective; with `python` it also improves equation-heavy papers, at 1.1–1.7× the time |
| `--require-gpu` | Fail if the pinned environment cannot use CUDA |
| `--minimum-memory` | Also constrain OCR-error and table-recognition batches |
| `--batch-size N` | Set the four constrained batch sizes; default 16 on a CUDA GPU with at least 7 GiB, otherwise (and with `--minimum-memory`) 1 |
| `--reload-models-every N` | Reload after N sequential PDFs; default 10 |
| `--legacy-per-document` | Load a new model process per PDF for diagnosis |
| `--disable-ocr` | Explicitly rough text-layer fallback, unsuitable for scans; not with `--quality scans` |
| `--marker-package SPEC` | Explicit version override; compatibility must be tested |

The options for batches, CUDA, reloading and the Marker package select `python`.
Its default batch size follows the device. On an 8 GB GPU, 16 converted the
benchmark documents 1.3–2.6× faster than 1 with the same olmOCR-Bench score;
on a CPU it was slower and used more RAM, so CPU runs keep 1
([bench/RESULTS.md](../bench/RESULTS.md)). The persistent worker retries a CUDA
out-of-memory error once using all six batch sizes of one. This does not remove recognition stages. Run one converter
at a time; concurrent jobs compete for the same memory. The per-document
diagnostic mode does not include that automatic retry.

The package can also be set through `MARKER_PACKAGE`; `MARKER_FORCE_OCR` and
`MARKER_DISABLE_OCR` accept `1`, `true`, or `yes`. CLI help lists the available
flags. Contradictory OCR options are rejected. Keep the pinned version unless
you intentionally test an override: this worker calls the 1.10.1 Python API.
The pin selects Marker itself, not a lock of every transitive dependency.

## Formats

The Markdown, its images and the provenance record are always written. A format
adds one file, which looks the same whichever quality made it.

`--format json` adds `paper.blocks.json`: `source`, `source_sha256` and `blocks` in
reading order.

```json
{"page": 4, "type": "heading", "bbox": [0.08, 0.36, 0.3, 0.38], "text": "3.1. Residual Learning", "level": 2}
```

- `page` counts from 1. `bbox` is left, top, right and bottom as parts of the page.
- `type` is `heading`, `text`, `list`, `table`, `figure`, `equation`, `caption`,
  `footnote`, `code`, `header` or `footer`.
- `text` is Markdown with LaTeX. Tables are HTML, which keeps joined cells.
- `image` is the picture of a figure, beside the file. `continues_previous` marks
  the rest of a paragraph that began in another column or on another page.

`--format chunks` adds `paper.chunks.jsonl`, with one chunk on each line, ready to
be embedded:

```json
{"id": "1e0651b6810e-10", "source": "paper.pdf", "pages": [3], "headings": ["Paper", "3.1. Residual Learning"], "text": "…", "images": []}
```

- A chunk ends at a heading or at 2,000 characters, about 500 tokens. Longer
  paragraphs are divided after a sentence. Tables, equations and code stay whole,
  so a chunk with a large table can be longer.
- Page headers, footers and page numbers are left out. A paragraph that goes on
  after a figure or on the next page is joined.
- `id` starts with the checksum of the PDF, so it is unique among documents.

With `light`, a format takes about twice the time, because the program writes one
format at a time. Changes that you make to the Markdown do not reach these files. A
later run with `--force` and without the format removes the file it had made.

## Outputs and verification

```text
reading-copies/
  paper.md
  paper_assets/
    figure.png
  paper.source.json
  paper.blocks.json    with --format json
  paper.chunks.jsonl   with --format chunks
```

The sidecar records a source path relative to the output directory, original
filename, SHA-256, timestamp, and conversion settings. On different Windows
drives, a relative path may not exist; the path is null and the filename/checksum
remain. Move the PDF and reading copies together to preserve links, or use the
checksum to recover the source after relocation. The record starts as
`quality_check: not-reviewed`; machine conversion is not human verification.

Existing output is replaced only after new Markdown, assets, and provenance have
been prepared. A reported conversion failure preserves the prior copy. Final
file replacements roll back on ordinary write errors; abrupt process or machine
termination during the replacement window is not a transaction guarantee.

Inspect representative PDF pages against the extraction: reading order, section
structure, tables, equations, citations, notes, and image references. Record the
pages checked and unresolved defects in your project notes. Fix malformed parts
locally without changing the source's meaning. Mechanical cleanup handles a
known escaped-superscript form and consecutive duplicate table separators.

Use clear checked Markdown for everyday paraphrases. Verify quotations, numbers,
equations, uncertain metadata, and extraction defects against the original.
Inspect the rendered page when the text layer is unreliable. Cite the original
publication and reuse checks when the relevant evidence has not changed.

## Troubleshooting

- **uvx missing:** only `python` needs it; install uv using its official instructions and reopen the shell.
- **CUDA unavailable:** check the driver and PyTorch environment; omit the
  requirement only if CPU/other upstream-supported execution is acceptable.
- **Out of memory:** use `--quality light`, or with `python` `--minimum-memory`, smaller documents, or a machine with
  more memory. Do not turn off OCR silently.
- **Corrupt text:** rerun the affected document with `--force --force-ocr` and
  compare source pages. Digital PDFs with good text do not need forced OCR.
- **Broken/missing image:** conversion fails rather than publishing a dangling
  local image link. Inspect the upstream extraction or use another converter.
- **Failed model download:** check network/cache availability. Offline package
  reuse does not mean the model weights are already cached.
