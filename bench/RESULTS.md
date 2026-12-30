# Benchmark results

Measured 18–30 December 2026 on one laptop: 16-core CPU, 30 GB RAM, NVIDIA
RTX 4060 Laptop GPU (8 GB, reported as 7.67 GiB). How to reproduce, and what
each column means: [README.md](README.md). Every table below is the output of
`python3 bench/report.py`, after `python3 bench/run.py <converter> <corpus>
--device cpu|gpu` for each row and `python3 bench/score.py` for the scores.
The row name is `<converter>-<device>`.

## Summary

- **The skill now uses small Rust programs on Linux x86-64**, chosen by the
  computer: `standard` (mineru-rs 4.5.6, tier `basic`) scores 73.1 ± 2.1 and
  `light` (marker-rs 2.2.1, mode `fast`) 65.9 ± 2.3. Both ran without the graphics
  card and with at most half of the processor. The five full documents took
  420 s and 23 s, against 842 s for the earlier pipeline on the GPU; the paper
  and the scan took 116 s and 6 s, against 8,174 s for it on the CPU. Peak memory
  was 3.3 GB and 2.8 GB. The rows are `skill-standard-cpu` and `skill-light-cpu`,
  measured on 29 December. All other `skill-` rows are the earlier pipeline,
  marker-pdf 1.10.1, which is now `--quality python`.
- **`light` reads equations since 30 December**, with the option `--read_formulas`
  of marker-rs 2.2.1-3: 71.0 ± 2.3 instead of 65.9, all of it from equations (arXiv
  76.4 instead of 60.6, scans 49.9 instead of 24.8). The five documents take 123 s
  instead of 23, of which the scan with its 195 equations takes 98; documents
  without equations take as long as before. The rows are `skill-light-formulas-cpu`,
  which is what `skill-light` runs now, and `skill-light-cpu` without the option.
  The laptop was also doing other work, so these times are not exact.
- **`best` and `scans` need a graphics card** and were measured on it on 30
  December: `best` (mineru-rs, tier `standard`) scores 79.9 ± 2.0 and `scans`
  (mineru-rs, tier `paddle`, which follows PaddleOCR-VL 1.8) 81.8 ± 1.9. Compared
  page by page, `scans` is 2.0 higher, with a 95% interval from −0.5 to 4.6, so
  that may be chance. On old scans it is 9.2 higher (1.9 to 18.1), and that is what
  it is for. The single pages took both about as long, but whole documents took
  `scans` 1.2 to 6 times as long: 1,563 s for the five. For `best`, the driver of
  the graphics card crashed on the Census report. A second try worked and took
  251 s, which makes about 504 s for all five; the table shows the first try. The
  skill now tries a file once more after such a crash.
- **The earlier pipeline's accuracy is mid-table.** On a 210-page sample of
  olmOCR-Bench it scores 71.5 ± 2.3. MinerU 4.4.6's `standard` tier (79.3)
  and Marker 2.2.1 `balanced` (78.5) are clearly better; MinerU `basic`
  (73.8) is level within the error bars. MarkItDown (28.7), PyMuPDF4LLM
  (37.7) and the fork of iamarunbrahma/pdf-to-markdown (38.0) are far behind, losing most on
  scans, equations and tables.
- **Batch size 16 on a GPU is faster at no measured cost.** Same score on
  the sample (71.5 ± 2.2), same images, 2.6× faster on the five full
  documents (769 s against 1970 s, run back to back) and 1.3× on ten pages.
  The text is not identical: on full documents the two outputs match at
  0.86–1.0 word similarity, and on the Census report both recover the PDF's
  own text layer equally well (word recall 0.921 against 0.927). On a CPU
  the result was mixed (faster on the paper, slower on the scan, 11% slower
  in total) and peak RAM rose from 9.6 GB to 15 GB. **`--quality python`
  defaults to 16 on a CUDA GPU with at least 7 GiB, and to 1 otherwise.**
- **`--force-ocr` helps equation-heavy pages** (74.5 against 71.5 overall;
  arXiv math 81.8 against 70.9) at 1.1–1.7× the conversion time (two
  back-to-back pairs on ten pages). It stays opt-in.
- **Figures:** Marker 2 `balanced` keeps far fewer images (31 against 73 on
  the full documents; the missed ones include plots, charts and diagrams),
  and Marker 2 `fast` keeps none. MinerU keeps fewer than the skill on full
  documents (51 against 73) and about the same on the sample (94 against 96).
- **Rust would not help** the earlier pipeline: its time is model inference.
  See [../docs/rust.md](../docs/rust.md).

## Accuracy, olmOCR-Bench sample

210 single pages, 30 from each of seven suites (seeded), 1,268 tests plus a
baseline test per page, scored by the upstream scorer. The ± is a 95%
bootstrap interval. These are not comparable with published full-set
scores: for example, olmOCR-Bench's published 76.1 for Marker 1.10.1 uses
`force_ocr` on the full set. "images" counts image links that resolve.

| Converter | Overall (95% CI) | arXiv math | scan math | tables | old scans | headers/footers | multi-column | tiny text | baseline | math tests | table tests | order tests | images |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| skill-scans-gpu | **81.8** ± 1.9 | 81.8 | 80.3 | 85.4 | 47.1 | 91.9 | 76.5 | 91.6 | 99.5 | 80.8 | 85.3 | 62.3 | 101 |
| skill-best-gpu | **79.9** ± 2.0 | 77.0 | 81.6 | 82.3 | 37.9 | 91.9 | 78.2 | 91.6 | 98.5 | 80.2 | 82.2 | 62.9 | 95 |
| mineru-standard-gpu | **79.3** ± 1.9 | 76.4 | 77.7 | 81.1 | 37.9 | 97.3 | 74.8 | 90.6 | 98.5 | 77.3 | 81.0 | 60.5 | 94 |
| marker2-balanced-vulkan-gpu | **78.5** ± 2.0 | 80.6 | 77.2 | 79.3 | 37.9 | 91.9 | 75.6 | 85.6 | 100.0 | 78.2 | 79.1 | 61.7 | 57 |
| skill-force-ocr-batch16-gpu | **74.5** ± 2.1 | 81.8 | 65.0 | 73.8 | 32.0 | 83.8 | 72.3 | 89.1 | 98.5 | 70.0 | 73.6 | 58.1 | 96 |
| mineru-basic-gpu | **73.8** ± 2.1 | 78.8 | 59.6 | 74.4 | 24.8 | 97.3 | 73.1 | 84.2 | 98.5 | 65.3 | 74.2 | 53.9 | 94 |
| skill-standard-cpu | **73.1** ± 2.1 | 78.8 | 54.5 | 81.7 | 21.6 | 91.9 | 76.5 | 84.2 | 96.1 | 61.7 | 81.6 | 55.1 | 93 |
| skill-gpu | **71.5** ± 2.3 | 70.9 | 60.9 | 73.2 | 32.0 | 83.8 | 67.2 | 85.1 | 98.5 | 63.8 | 73.0 | 54.5 | 96 |
| skill-batch16-gpu | **71.5** ± 2.2 | 70.9 | 61.4 | 73.2 | 32.0 | 83.8 | 67.2 | 85.1 | 98.5 | 64.2 | 73.0 | 54.5 | 96 |
| skill-light-formulas-cpu | **71.0** ± 2.3 | 76.4 | 49.9 | 75.6 | 29.4 | 83.8 | 68.9 | 84.2 | 100.0 | 57.7 | 75.5 | 53.9 | 72 |
| skill-light-cpu | **65.9** ± 2.3 | 60.6 | 24.8 | 75.6 | 29.4 | 83.8 | 68.9 | 84.2 | 100.0 | 35.4 | 75.5 | 53.9 | 72 |
| marker2-fast-cpu | **65.7** ± 2.2 | 60.6 | 24.8 | 76.2 | 29.4 | 82.4 | 68.1 | 84.2 | 100.0 | 35.4 | 76.1 | 53.3 | 0 |
| marker2-fast-math-cpu | **65.7** ± 2.2 | 60.6 | 24.8 | 76.2 | 29.4 | 82.4 | 68.1 | 84.2 | 100.0 | 35.4 | 76.1 | 53.3 | 0 |
| oar-indra-math-cpu | **59.0** ± 2.3 | 46.1 | 2.0 | 63.4 | 28.1 | 81.1 | 68.1 | 83.2 | 100.0 | 15.1 | 63.2 | 53.3 | 0 |
| docling-gpu | **54.5** ± 2.0 | 0.0 | 0.0 | 72.6 | 23.5 | 86.5 | 68.1 | 87.6 | 98.1 | 0.0 | 72.4 | 50.9 | 157 |
| marker2-no_ocr-cpu | **39.0** ± 2.3 | 0.0 | 0.0 | 28.0 | 13.7 | 82.4 | 68.1 | 50.0 | 69.4 | 0.0 | 28.2 | 48.5 | 1 |
| fork-gpu | **38.0** ± 2.1 | 31.5 | 0.0 | 20.7 | 13.1 | 79.7 | 45.4 | 13.4 | 100.0 | 9.4 | 20.2 | 32.3 | 279 |
| pymupdf4llm-cpu | **37.7** ± 2.3 | 0.0 | 0.0 | 60.4 | 19.0 | 35.1 | 56.3 | 31.7 | 99.5 | 0.0 | 60.1 | 41.9 | 288 |
| markitdown-cpu | **28.7** ± 2.3 | 0.0 | 0.0 | 21.3 | 13.7 | 37.8 | 44.5 | 41.1 | 70.9 | 0.0 | 20.9 | 31.7 | 0 |


- `docling-gpu` and `markitdown-cpu` emit no LaTeX, so every math test fails.
- `marker2-fast-math-cpu` enables Marker 2's math option and gave
  byte-identical output to `fast`.
- `oar-indra-math-cpu` is the Rust port of Marker 2's OCR models, with math.
- One page (`old_scans_math/1_pg72`) comes out empty from every skill
  variant, so they show 209/210 below.

## Published, not reproduced

Larger models that would not fit or were not run on an 8 GB GPU, with the
scores their sources report on the **full** olmOCR-Bench. They are not
comparable with the sample scores above, but they show where the state of
the art is.

| System | Overall | Source |
| --- | --- | --- |
| Chandra OCR 0.1.0 (Datalab) | 83.1 ± 0.9 | olmOCR README at the scorer commit |
| Infinity-Parser 7B | 82.5 | olmOCR README at the scorer commit |
| olmOCR v0.4.0 (Ai2, 7B) | 82.4 ± 1.1 | olmOCR README at the scorer commit |
| PaddleOCR-VL | 80.0 ± 1.0 | olmOCR README at the scorer commit |
| Marker 1.10.1, `force_ocr` | 76.1 ± 1.1 | olmOCR README at the scorer commit |
| DeepSeek-OCR | 75.7 ± 1.0 | olmOCR README at the scorer commit |
| MinerU 2.5.4 | 75.2 ± 1.1 | olmOCR README at the scorer commit |
| Marker 2.2.1 `balanced` | 85.6 | Marker 2.2.1 README (vendor) |
| Marker 2.2.1 `vllm` (Surya 2.5, 0.69B) | 83.7 | Marker 2.2.1 README (vendor) |
| Marker 2.2.1 `fast` | 77.8 | Marker 2.2.1 README (vendor) |

On this sample Marker 2 measured lower than its README claims: 78.5 for
`balanced` and 65.7 for `fast`. The sample differs from the full set, and
`balanced` here ran Surya 2.5 as quantised GGUF weights in `llama-server`
rather than Datalab's vLLM setup, which may explain part of the gap; this
benchmark does not separate the two causes.

## Speed and resources

Conversion time excludes environment setup and model download. Peak RAM is
resident plus swapped memory of the process tree; the five rows without a
load figure (`skill-gpu`, `marker2-fast-cpu`, `marker2-no_ocr-cpu`,
`markitdown-cpu`, `pymupdf4llm-cpu` on olmOCR) were measured before swap was
counted and before load was recorded, so their RAM is a lower bound. The
laptop was shared with other work: load averages ranged from 2 to 86, so
treat single timings as ±30% and trust only back-to-back pairs.
`docling-cpu`'s wall time includes an hour of measuring its environment's
size, which `run.py` now does once per environment.

### Resources, olmOCR-Bench sample (210 single pages)

| Run | Files OK | Wall time | Conversion time | Images | Peak RAM | Peak GPU memory | Python env | Model weights |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| docling-gpu | 210/210 | 426 s | 416 s | 157 | 4.8 GB | 1.8 GB | 6.1 GB | 506 MB |
| fork-gpu | 210/210 | 847 s | 819 s | 279 | 3.1 GB | 2.8 GB | 6.1 GB | 1.8 GB |
| marker2-balanced-vulkan-gpu | 210/210 | 3517 s | 3264 s | 57 | 13.2 GB | 3.7 GB | 563 MB | 1.4 GB |
| marker2-fast-cpu | 210/210 | 177 s | 173 s | 0 | 1.4 GB | – | 563 MB | – |
| marker2-fast-math-cpu | 210/210 | 680 s | 260 s | 0 | 1.2 GB | – | 563 MB | 109 MB |
| marker2-no_ocr-cpu | 147/210 | 87 s | 82 s | 1 | 1.1 GB | – | 563 MB | – |
| markitdown-cpu | 150/210 | 26 s | 26 s | 0 | 195 MB | – | 225 MB | – |
| mineru-basic-gpu | 209/210 | 1177 s | 1172 s | 94 | 3.4 GB | 3.8 GB | 622 MB | 839 MB |
| mineru-standard-gpu | 209/210 | 814 s | 814 s | 94 | 2.8 GB | 4.0 GB | 622 MB | 5.3 GB |
| oar-indra-math-cpu | 210/210 | 283 s | 191 s | 0 | 2.0 GB | – | 77 MB | 97 MB |
| pymupdf4llm-cpu | 209/210 | 725 s | 724 s | 288 | 525 MB | – | 255 MB | – |
| skill-best-gpu | 210/210 | 1858 s | 1856 s | 95 | 1.4 GB | 3.1 GB | none | 1.6 GB |
| skill-scans-gpu | 210/210 | 1978 s | 1978 s | 101 | 2.4 GB | 3.4 GB | none | 2.1 GB |
| skill-light-formulas-cpu | 210/210 | 1033 s | 1031 s | 72 | 1.1 GB | – | none | 715 MB |
| skill-light-cpu | 210/210 | 159 s | 157 s | 72 | 946 MB | – | none | 110 MB |
| skill-standard-cpu | 210/210 | 1915 s | 1915 s | 93 | 2.9 GB | – | none | 409 MB |
| skill-batch16-gpu | 209/210 | 2950 s | 2819 s | 96 | 4.7 GB | 5.6 GB | 5.8 GB | 3.2 GB |
| skill-force-ocr-batch16-gpu | 209/210 | 5852 s | 5475 s | 96 | 4.7 GB | 5.8 GB | 5.8 GB | 3.2 GB |
| skill-gpu | 209/210 | 8264 s | 8028 s | 96 | 2.9 GB | 4.9 GB | 5.8 GB | 3.2 GB |

### Resources, full documents

| Run | Files OK | Wall time | Conversion time | Images | Peak RAM | Peak GPU memory | Python env | Model weights |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| docling-cpu | 5/5 | 2957 s | 1288 s | 74 | 4.7 GB | – | 6.1 GB | 506 MB |
| docling-gpu | 5/5 | 363 s | 346 s | 74 | 5.4 GB | 1.9 GB | 6.1 GB | 506 MB |
| fork-gpu | 5/5 | 101 s | 87 s | 367 | 3.3 GB | 1.1 GB | 6.1 GB | 1.8 GB |
| marker2-balanced-vulkan-gpu | 5/5 | 537 s | 520 s | 31 | 17.2 GB | 3.6 GB | 563 MB | 1.4 GB |
| marker2-fast-cpu | 5/5 | 128 s | 99 s | 0 | 5.6 GB | – | 563 MB | 109 MB |
| marker2-no_ocr-cpu | 4/5 | 165 s | 112 s | 7 | 5.0 GB | – | 563 MB | 109 MB |
| markitdown-cpu | 4/5 | 217 s | 37 s | 0 | 177 MB | – | 225 MB | – |
| mineru-basic-cpu | 5/5 | 622 s | 622 s | 51 | 6.8 GB | – | 622 MB | 5.3 GB |
| mineru-basic-gpu | 5/5 | 1018 s | 1017 s | 51 | 4.5 GB | 3.7 GB | 622 MB | 5.3 GB |
| mineru-standard-gpu | 5/5 | 624 s | 623 s | 51 | 4.8 GB | 4.8 GB | 622 MB | 5.3 GB |
| oar-indra-math-cpu | 5/5 | 201 s | 149 s | 0 | 760 MB | – | 77 MB | 97 MB |
| pymupdf4llm-cpu | 5/5 | 158 s | 155 s | 104 | 590 MB | – | 255 MB | – |
| skill-best-gpu | 4/5 | 558 s | 253 s | 45 | 2.7 GB | 4.2 GB | none | 1.6 GB |
| skill-scans-gpu | 5/5 | 1563 s | 1563 s | 62 | 1.7 GB | 3.6 GB | none | 2.1 GB |
| skill-light-formulas-cpu | 5/5 | 123 s | 123 s | 49 | 3.0 GB | – | none | 715 MB |
| skill-light-cpu | 5/5 | 23 s | 23 s | 49 | 2.8 GB | – | none | 110 MB |
| skill-standard-cpu | 5/5 | 420 s | 414 s | 57 | 3.3 GB | – | none | 409 MB |
| skill-batch16-gpu | 5/5 | 842 s | 769 s | 73 | 8.4 GB | 6.1 GB | 5.8 GB | 3.2 GB |
| skill-batch4-gpu | 5/5 | 1621 s | 1371 s | 73 | 7.8 GB | 6.0 GB | 5.8 GB | 3.2 GB |
| skill-gpu | 5/5 | 1989 s | 1970 s | 73 | 7.6 GB | 5.8 GB | 5.8 GB | 3.2 GB |

### Per-document conversion time

| Run | paper-2col (12 p) | tables-report (62 p) | slides (23 p) | long (183 p) | scan (12 p) |
| --- | --- | --- | --- | --- | --- |
| docling-cpu | 46 s | 543 s | 70 s | 495 s | 133 s |
| docling-gpu | 7 s | 52 s | 25 s | 228 s | 34 s |
| fork-gpu | 3 s | 10 s | 17 s | 47 s | 10 s |
| marker2-balanced-vulkan-gpu | 55 s | 231 s | 39 s | 89 s | 107 s |
| marker2-fast-cpu | 7 s | 35 s | 6 s | 43 s | 8 s |
| marker2-no_ocr-cpu | 6 s | 74 s | 2 s | 24 s | failed |
| markitdown-cpu | 2 s | 8 s | 1 s | 27 s | failed |
| mineru-basic-cpu | 30 s | 152 s | 26 s | 240 s | 174 s |
| mineru-basic-gpu | 30 s | 80 s | 32 s | 258 s | 618 s |
| mineru-standard-gpu | 18 s | 267 s | 34 s | 199 s | 104 s |
| oar-indra-math-cpu | 0 s | 149 s | 0 s | 0 s | 0 s |
| pymupdf4llm-cpu | 6 s | 38 s | 21 s | 40 s | 50 s |
| skill-best-gpu | 16 s | failed | 10 s | 119 s | 108 s |
| skill-scans-gpu | 80 s | 590 s | 47 s | 714 s | 131 s |
| skill-light-formulas-cpu | 7 s | 9 s | 1 s | 7 s | 98 s |
| skill-light-cpu | 3 s | 8 s | 1 s | 8 s | 3 s |
| skill-standard-cpu | 27 s | 130 s | 12 s | 156 s | 89 s |
| skill-batch16-gpu | 133 s | 179 s | 17 s | 184 s | 256 s |
| skill-batch4-gpu | 220 s | 356 s | 243 s | 302 s | 249 s |
| skill-gpu | 458 s | 483 s | 37 s | 432 s | 560 s |

### Resources, two documents on CPU (paper and scan)

| Run | Files OK | Wall time | Conversion time | Images | Peak RAM | Peak GPU memory | Python env | Model weights |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| skill-batch16-cpu | 2/2 | 9063 s | 9051 s | 12 | 14.8 GB | – | 5.8 GB | 3.2 GB |
| skill-cpu | 2/2 | 8187 s | 8174 s | 12 | 9.3 GB | – | 5.8 GB | 3.2 GB |

### Resources, ten olmOCR-Bench pages on GPU (batch-size test)

| Run | Files OK | Wall time | Conversion time | Images | Peak RAM | Peak GPU memory | Python env | Model weights |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| skill-batch16-compile-gpu | 0/10 | 21 s | 0 s | 0 | 2.3 GB | 7.4 GB | 5.8 GB | 3.2 GB |
| skill-batch16-gpu | 10/10 | 222 s | 206 s | 3 | 3.5 GB | 5.7 GB | 5.8 GB | 3.2 GB |
| skill-batch64-gpu | 10/10 | 213 s | 167 s | 3 | 3.5 GB | 6.6 GB | 5.8 GB | 3.2 GB |
| skill-force-ocr-batch16-gpu | 10/10 | 256 s | 229 s | 3 | 3.5 GB | 5.7 GB | 5.8 GB | 3.2 GB |
| skill-gpu | 10/10 | 187 s | 175 s | 3 | 3.4 GB | 4.1 GB | 5.8 GB | 3.2 GB |

The table keeps only each run's latest repeat. The comparisons come from
back-to-back pairs, with the load average at the start of each run:
batch 1 then 16, 175 s and 134 s (load 2–4); forced OCR then plain, both at
batch 16, 262 s and 154 s (load 22–28), then 229 s and 206 s (load 7–45,
the plain run disturbed).

The full documents are an arXiv paper (two columns, equations), a
table-heavy Census report, a NIST slide deck, a 183-page NIST standard and
a 12-page image-only scan. `oar-indra-math-cpu` converts them as one batch,
so its whole time lands on the first file. Two smaller directories were used for slow or repeated runs; a run on a
directory is named after it
(`python3 bench/run.py skill-batch16 $BENCH_DIR/sub10 --device gpu`):

```sh
mkdir $BENCH_DIR/docs-small && ln -s $BENCH_DIR/docs/{resnet,naca}*.pdf $BENCH_DIR/docs-small/
mkdir $BENCH_DIR/sub10 && cd $BENCH_DIR/olmocr/pdfs && cp arxiv_math/2503.0{4226_pg3,4471_pg7,4577_pg2,4932_pg20,5000_pg9}.pdf \
  old_scans/1{1,2}.pdf tables/{022b5843eb82c5e76fb3da69a0c432187f6c_pg1,137297b4b1d29d3ff3b0eb2f7295670c4735_pg4,240cc9b2701d8110eac95cc55b06c8198f54_pg10}_pg1.pdf $BENCH_DIR/sub10/
```

Notes on individual rows:

- `skill-batch16-compile-gpu` turns on Surya's `torch.compile` path. It ran
  out of GPU memory on the first page at batch 16 on 8 GB.
- `skill-batch64-gpu` took 167 s against 160 s for batch 16 in the same
  session, and peaked at 6.6 GB.
- MinerU's GPU path (WebGPU over Vulkan) was slower than its CPU path on
  the scan in all three GPU runs (399–618 s against 174–181 s on CPU).
- `marker2-balanced-vulkan-gpu` runs Surya 2.5 in `llama-server` (Vulkan
  build) on the NVIDIA GPU; its RAM figure includes that server.
- MinerU's weights column on the full documents counts both tiers'
  downloads (5.3 GB), because `mineru-standard` had run by then; the
  `basic` tier alone downloaded 839 MB (its olmOCR row).

## Recommendations

1. **Done: batch 16 on GPUs with at least 7 GiB.** Supported by the scored
   sample, the back-to-back full-document pair and identical images. The
   worker's existing out-of-memory retry at batch 1 still applies.
2. **Keep `--force-ocr` opt-in, and suggest it for equation-heavy or
   scanned-math PDFs.** It gained 11 points on arXiv math and 4 on scanned
   math, at 1.1–1.7× the conversion time.
3. **Consider MinerU `standard` as the engine.** It scored 7.8 points
   higher than the skill, ran 3.5× faster than the skill at batch 16 on the
   sample (814 s against 2819 s, at different machine loads), and needs a 622 MB environment rather
   than 5.8 GB (with weights, 5.9 GB against 9.0 GB). Against it: fewer images on full documents (51 against 73),
   a different output layout to adapt to, and its licence (Apache-2.0 with
   extra terms: a commercial licence above 100M monthly users or $20M
   monthly revenue, and online services must credit MinerU). This is an
   engine switch, not a setting, so it is left to the maintainer.
4. **Not recommended:** Marker 2 `balanced` (fewer figures, needs a
   separate `llama-server` or NVIDIA Docker, 13–17 GB RAM), Marker 2 `fast`
   (65.7, no figures; only for CPU-only speed), `torch.compile` (out of
   memory on 8 GB), batch 64, and a Rust rewrite.
5. **CPU-only machines** are slow with the skill: 2.3 hours for the paper
   and the scan. If that matters more than accuracy, Marker 2 `fast`
   converted all five documents in 99 s.

## Licences

Marker and Surya, including Marker 2 and the Indra models used by
`oar-ocr`: [../docs/lineage.md](../docs/lineage.md) and
[../docs/rust.md](../docs/rust.md). The others, from their package metadata
and READMEs: Docling 2.159 and MarkItDown 0.1.10 are MIT; PyMuPDF4LLM
depends on PyMuPDF, which is AGPL-3.0 or a commercial licence from Artifex;
MinerU 4.4.6 is Apache-2.0 with the extra terms in recommendation 3.
