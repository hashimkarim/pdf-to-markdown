# pdf-to-markdown

<p>
  <a href="LICENSE"><picture><source media="(prefers-color-scheme: dark)" srcset="https://shieldcn.dev/badge/license-MIT-3b82f6.svg?variant=outline&mode=dark"><img alt="license: MIT" src="https://shieldcn.dev/badge/license-MIT-3b82f6.svg?variant=outline&mode=light"></picture></a>
  <a href="https://agentskills.io"><picture><source media="(prefers-color-scheme: dark)" srcset="https://shieldcn.dev/badge/format-Agent%20Skill-8b5cf6.svg?variant=outline&mode=dark"><img alt="format: Agent Skill" src="https://shieldcn.dev/badge/format-Agent%20Skill-8b5cf6.svg?variant=outline&mode=light"></picture></a>
  <a href="https://github.com/hashimkarim/pdf-to-markdown/actions/workflows/test.yml"><picture><source media="(prefers-color-scheme: dark)" srcset="https://shieldcn.dev/github/ci/hashimkarim/pdf-to-markdown.svg?workflow=test.yml&branch=main&variant=outline&mode=dark"><img alt="tests" src="https://shieldcn.dev/github/ci/hashimkarim/pdf-to-markdown.svg?workflow=test.yml&branch=main&variant=outline&mode=light"></picture></a>
</p>

An agent skill that turns PDFs (papers, reports, manuals, scans) into
Markdown your agent can read, with the figures pulled out as images and a
record of exactly which PDF each file came from.

It is made to be light. It looks at the computer it runs on and picks one of
these, and your agent can choose another:

| `--quality` | Runs | Score | Five long documents | Memory |
| --- | --- | --- | --- | --- |
| `light` | [marker-rs](https://github.com/hashimkarim/marker-rs), `fast` | 71.0 | 2 min | 3.0 GB |
| `standard` | [mineru-rs](https://github.com/hashimkarim/mineru-rs), `basic` | 73.1 | 7 min | 3.3 GB |
| `best` | mineru-rs, `standard`; needs a graphics card | 79.9 | 8 min | 4.2 GB on the card |
| `scans` | mineru-rs, `paddle`, for old scans; needs a graphics card | 81.8 | 26 min | 3.6 GB on the card |
| `python` | [Marker](https://github.com/datalab-to/marker) 1.10.1, on an 8 GB GPU | 71.5 | 14 min | 8.4 GB |

The score is out of 100, on 210 pages of
[olmOCR-Bench](https://huggingface.co/datasets/allenai/olmOCR-bench). `light` and
`standard` were measured on a 16-thread laptop without its graphics card, using
half of the processor, which is their default limit. The five documents have 292
pages together. `best` and `scans` used the 8 GB graphics card of that laptop. On old
scans alone `scans` gets 47.1 and `best` 37.9; on the rest they are about level.
[bench/RESULTS.md](bench/RESULTS.md) has the details and other converters.

`light` and `standard` run on Linux and Windows (x86-64) and on macOS with Apple
silicon, `best` and `scans` only on Linux. Other computers, such as Macs with Intel
processors, use `python`. Nothing is uploaded anywhere.

## Why not MarkItDown?

[MarkItDown](https://github.com/microsoft/markitdown) is a good general
converter for many formats. Its built-in PDF converter reads the embedded
text layer (pdfminer and pdfplumber) and guesses tables from word positions.
That loses a lot in technical documents:

| | pdf-to-markdown | MarkItDown's built-in PDF converter |
| --- | --- | --- |
| Scanned pages | Local OCR | No text (OCR is a separate plugin) |
| Equations | LaTeX | Flattened text |
| Tables | Table recognition model | Guessed from word alignment |
| Figures | Extracted, linked images | Dropped |
| Multi-column reading order | Layout model | Text-layer order |
| Source record | Checksum and settings per file | None |

The trade-off: models are downloaded on first use, and it is slower. MarkItDown
scores 28.7 on the same pages and takes 26 s for all 210, where `light` takes 17 minutes, most of them for
equations.

## Install

With the [skills CLI](https://github.com/vercel-labs/skills), for every
agent on your machine (Claude Code, Codex, Gemini CLI, Cursor and others):

```sh
npx skills add hashimkarim/pdf-to-markdown -g
```

Or copy `skills/pdf-to-markdown` into your agent's skills folder,
such as `~/.claude/skills/`.

Converting needs Python 3.10+. `--quality python` also needs
[uv](https://docs.astral.sh/uv/getting-started/installation/) (for `uvx`). A GPU is
optional.

## Use

Ask your agent, for example:

```text
Convert the PDFs in papers/ to Markdown in notes/ and check a few pages against the originals.
```

Or run the wrapper yourself:

```sh
python3 skills/pdf-to-markdown/scripts/convert.py papers --output-dir notes --dry-run
```

Remove `--dry-run` to convert. Each PDF becomes `name.md`, a
`name_assets/` folder of images, and `name.source.json`. Options, outputs
and troubleshooting: [docs/usage.md](docs/usage.md).

### Markdown, JSON or chunks

| `--format` | You also get | For |
| --- | --- | --- |
| `markdown` (default) | – | an agent that reads or works with a document |
| `chunks` | `name.chunks.jsonl`: pieces of about 500 tokens with their pages and headings | search over many documents (RAG) |
| `json` | `name.blocks.json`: every block with its type, page and place on it | your own scripts |

The two files look the same whichever `--quality` made them. `python` does not have
them. [docs/usage.md](docs/usage.md#formats) describes the fields.

## Origin

Called convert-pdfs-to-markdown until 29 December 2026.
Split out of [thesis-skills](https://github.com/hashimkarim/thesis-skills),
where it started as the PDF step of a thesis workflow.

## License

MIT. The programs and models it downloads have their own licences. The models of
`light` and `python` are Datalab's: free for personal use and research, but not for
companies with more than 5 million US dollars in yearly revenue or funding, or
for competitors of Datalab. `standard`, `best` and `scans` are under
[MinerU's licence](https://github.com/hashimkarim/mineru-rs/blob/main/LICENSE.md),
which has a limit only for very large companies. The model that reads for `scans` is
[PaddleOCR-VL 1.8](https://huggingface.co/PaddlePaddle/PaddleOCR-VL-1.8-GGUF), Apache-2.0.
