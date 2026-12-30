---
name: pdf-to-markdown
description: Convert scholarly or technical PDFs into local Markdown reading copies with extracted images and traceable sources, and into JSON or chunks for search (RAG) if wanted, or diagnose and repair poor PDF extraction.
---

# Convert PDFs to Markdown

Preserve the PDF as the canonical source. Use checked Markdown for ordinary
reading and paraphrasing. Check the PDF for exact details or extraction defects.
Read project instructions if present; resolve project paths from them
and bundled script paths from this skill's own directory.

## Convert

Use a maintained project converter when one exists and meets the task. Otherwise
run this skill's bundled `scripts/convert.py` with Python 3.10+:

```bash
python /path/to/this/skill/scripts/convert.py "papers" --output-dir "literature/markdown" --dry-run
python /path/to/this/skill/scripts/convert.py "papers" --output-dir "literature/markdown"
```

Replace `/path/to/this/skill` with the directory containing this `SKILL.md` as
reported by the host. It is not a literal installation path. Quote paths with
spaces. A dry run downloads nothing.

It picks what to convert with by the computer, and says what it took. Leave that
to it unless there is a reason below.

| `--quality` | Take it when | Needs |
| --- | --- | --- |
| `light` | the computer is weak or busy, there are very many files, or several agents convert at once | about 3 GB of memory |
| `standard` | tables, equations or scans matter | up to 4.5 GB of memory, 4 processor threads |
| `best` | `standard` got hard pages wrong, and it is Linux with a graphics card | about 6 GB of graphics memory |
| `scans` | the pages are old scans, such as typewritten or faded ones, and it is Linux with a graphics card | about 4 GB of graphics memory |
| `python` | it is a Mac with an Intel processor or another system without the others, or an option of Marker 1.10.1 is needed | `uvx`; more memory; slow without a CUDA GPU |

On Linux and Windows x86-64 and on Macs with Apple silicon, `auto` takes `standard`,
or `light` if less than 5 GB of memory is free or there are fewer than 4 threads; if
`standard` fails on a file, it tries that file with `light`. Elsewhere it takes
`python`. The first run downloads the program (47 to 74 MB) and its models (0.4 to 2.2 GB).

- `--cpu-limit PERCENT` (default 50) keeps the conversion to that part of the
  processor, with low priority. Use 25 if the user is working on a small
  computer, 100 if nobody waits for it. Not for `python`. On a Mac, `standard` only
  gets low priority.
- `light` takes about half a second more for each equation, so a scan full of maths
  takes it as long as `standard`, which reads slightly more of them right.
- `scans` reads old scans better than `best`, and other pages about as well, but a
  long document takes it up to six times as long. Do not take it for a PDF with good text.
  It cannot be combined with `--disable-ocr`.
- The models of `light` and `python` are Datalab's. Their licence excludes companies
  with over 5 million US dollars in yearly revenue or funding, and competitors of
  Datalab. Say so if the use looks commercial, and offer `standard`.
- Use `--force --force-ocr` for a demonstrated corrupt character map or bad
  embedded text layer. Do not force OCR across a corpus without a reason.
- Existing Markdown is skipped. `--force` requests regeneration; failed
  conversion preserves the previous output. Inspect any hand edits first.
- `--disable-ocr` is an explicitly rough text-layer fallback. Record that choice.
  Do not silently use it in place of full conversion.

Only for `python`: `--require-gpu`, `--minimum-memory` after memory pressure,
`--batch-size`, `--legacy-per-document` and `--marker-package`; any of them
selects it. Do not start several `python`, `best` or `scans` runs at once.

## Choose the format

Markdown is always written, and is what to read yourself. `--format` adds one file:

| `--format` | Adds | Take it for |
| --- | --- | --- |
| `markdown` (default) | nothing | reading, quoting, summarising, editing |
| `chunks` | `<name>.chunks.jsonl`, one piece of up to about 500 tokens a line, with its pages, the headings above it and its images | a search index or RAG over many documents |
| `json` | `<name>.blocks.json`, every heading, paragraph, table, equation and figure with its page and place | scripts, such as taking out all tables or marking a passage in the PDF |

Do not make chunks for a few documents that you can read or search as Markdown.
If the Markdown is already there, `--format` needs `--force`, which replaces it;
look for hand edits first. Checks and corrections of the Markdown do not reach the
added file. Not for `python`.

## Check the result

Inspect representative source pages and the corresponding Markdown. Check
reading order, headings, lists, tables, equations, citations, footnotes, and
image links. Record checked pages and unresolved defects; conversion success
does not prove extraction accuracy. A machine provenance file records the source
mapping, not human QA.

Apply targeted cleanup to malformed passages without changing their meaning.
For exact quotations, numerical values, equations, uncertain bibliographic
details, or ambiguous text, verify the original PDF. Inspect its rendered page
when OCR is doubtful. Reuse checks when source and claim scope are unchanged.

If quality remains poor, compare another suitable local converter and record
the difference. Rough text extraction is a fallback for discovery, not verified
quotation. Cite the original publication, not the Markdown conversion.

## Output

Each source produces `<name>.md`, optional `<name>_assets/` images, the file of
`--format`, and `<name>.source.json` with the relative source path, checksum, and conversion
settings. Directory inputs retain relative subdirectories. Conflicting output
names fail before conversion; choose a common input root or separate output
directories. Image links are relative and angle-wrapped for spaces and punctuation.
