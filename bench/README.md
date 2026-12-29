# Benchmark

Reproducible comparison of this skill against other PDF-to-Markdown
converters. Results and recommendations: [RESULTS.md](RESULTS.md).

Two corpora, neither committed:

- **Accuracy:** a fixed, seeded sample of
  [olmOCR-Bench](https://huggingface.co/datasets/allenai/olmOCR-bench)
  (ODC-BY): 30 single-page PDFs from each of its seven suites, 210 pages
  and 1,268 tests plus one baseline test per page. They are scored by the
  upstream scorer from [allenai/olmocr](https://github.com/allenai/olmocr)
  at a pinned commit. The sample and its checksums are in
  `manifests/olmocr_sample.json`.
- **Speed, memory and images:** five public documents fetched by URL and
  checked by SHA-256 (`manifests/docs.json`). They are a two-column arXiv
  paper, a table-heavy Census report, a NIST slide deck, a 183-page NIST
  standard, and an image-only scan rasterised from a 1953 NACA report.
  These have no reference Markdown.

## Run it

Linux, Python 3.10+, [uv](https://docs.astral.sh/uv/). Caches and outputs go
to `$BENCH_DIR` (default `~/.cache/convert-pdfs-bench`), outside the repo.

```sh
export BENCH_DIR=~/bench-cache
uvx --from 'huggingface_hub[cli]' hf download allenai/olmOCR-bench --repo-type dataset \
  --revision 54a96a6fb6a2bd3b297e59869491db4d3625b711 --local-dir $BENCH_DIR/olmocr-bench
python3 bench/olmocr_sample.py prepare --dataset $BENCH_DIR/olmocr-bench
uv run --no-project --python 3.12 --with pypdfium2==5.15.2 --with pillow==13.0.0 bench/fetch_docs.py

python3 bench/run.py skill olmocr --device gpu      # one converter, one corpus
python3 bench/run.py marker2-fast docs --device cpu
python3 bench/score.py                              # score every olmOCR run
python3 bench/report.py                             # print the tables
```

`python3 bench/run.py --help` lists the converters. Each runs in its own
pinned uv environment, one at a time, with its models loaded once per run.
`run.py` records the following in `$BENCH_DIR/runs/<corpus>/<run>/run.json`:

- wall time and per-file time;
- peak RAM, as resident plus swapped memory of the whole process tree;
- peak GPU memory, as `nvidia-smi` usage above the idle baseline;
- output size per file (empty output counts as a failure);
- images that resolve to a file or inline data;
- installed package size and versions;
- model weights on disk.

`--device cpu` hides the GPU from CUDA, PyTorch, ONNX Runtime and MinerU.

Two extra scripts:

- `profile_marker2.py` splits Marker 2's time by library.
- `rust/indra_python_vs_rust.sh` times the same Indra OCR pipeline in
  Python and in the Rust port in oar-ocr; see [../docs/rust.md](../docs/rust.md).
  The Rust converter row needs `OAR_BIN` (an `oar` binary built from
  oar-ocr 0.12.0) and `OAR_MODELS`, the `datalab-to/indra-ocr` v1.1.0
  models.

The fork row needs a checkout of
[hashimkarim/pdf-to-markdown-fork-webapp](https://github.com/hashimkarim/pdf-to-markdown-fork-webapp)
in `$BENCH_DIR/fork` (or pass `--fork`).
