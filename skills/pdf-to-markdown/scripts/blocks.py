"""The blocks of a document in one form, whichever program read it, and chunks of them for search."""

from __future__ import annotations

from html.parser import HTMLParser
import json
from pathlib import Path
import re
from urllib.parse import quote

SUFFIXES = {"json": ".blocks.json", "chunks": ".chunks.jsonl"}
# About 500 tokens, which every common embedding model takes.
CHUNK_CHARACTERS = 2000
# On every page again, so of no use in a search.
PAGE_FURNITURE = {"header", "footer"}
MARKER_TYPES = {
    "SectionHeader": "heading", "ListGroup": "list", "ListItem": "list", "Table": "table", "TableGroup": "table",
    "TableOfContents": "table", "Form": "table", "Figure": "figure", "FigureGroup": "figure", "Picture": "figure",
    "PictureGroup": "figure", "Equation": "equation", "Caption": "caption", "Footnote": "footnote",
    "PageHeader": "header", "PageFooter": "footer", "Code": "code",
}
MINERU_TYPES = {
    "doc_title": "heading", "paragraph_title": "heading", "table": "table", "image": "figure", "chart": "figure",
    "equation": "equation", "page_footnote": "footnote", "header": "header", "footer": "footer",
    "page_number": "footer", "aside_text": "header", "code": "code",
}


class _Text(HTMLParser):
    """Marker's HTML as Markdown text. Tables stay HTML, as in the Markdown of mineru-rs."""

    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []
        self.table = 0

    def handle_starttag(self, tag, attrs):
        if tag == "table":
            self.table += 1
        if self.table:
            self.parts.append(self.get_starttag_text())
        elif tag == "math":
            self.parts.append("\n$$" if ("display", "block") in attrs else "$")
            self.closing = "$$\n" if ("display", "block") in attrs else "$"
        elif tag in ("sup", "sub"):
            self.parts.append(f"<{tag}>")
        elif tag == "li":
            self.parts.append("\n- ")
        elif tag in ("br", "p"):
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if self.table:
            self.parts.append(f"</{tag}>")
            self.table -= tag == "table"
        elif tag == "math":
            self.parts.append(self.closing)
        elif tag in ("sup", "sub"):
            self.parts.append(f"</{tag}>")
        elif tag == "p":
            self.parts.append("\n")

    def handle_data(self, data):
        # The HTML of a table stays HTML, so what was escaped there stays so.
        self.parts.append(data.replace("&", "&amp;").replace("<", "&lt;") if self.table else data)


def html_text(html: str) -> str:
    parser = _Text()
    parser.feed(html)
    parser.close()
    lines = (re.sub(r"[ \t]+", " ", line).strip() for line in "".join(parser.parts).splitlines())
    return "\n".join(line for line in lines if line)


def _box(box: list[float], width: float, height: float) -> list[float]:
    """Left, top, right and bottom as parts of the page."""
    return [round(value / size, 4) for value, size in zip(box, (width, height, width, height))]


def _block(page: int, kind: str, box: list[float], text: str, level: int = 0, image: str | None = None,
           continues: bool = False) -> dict:
    block = {"page": page, "type": kind, "bbox": box, "text": text}
    if kind == "heading":
        block["level"] = level
    if image:
        block["image"] = image
    if continues:
        block["continues_previous"] = True
    return block


def from_marker(document: dict, images: dict[str, str]) -> list[dict]:
    blocks = []
    for item in document["blocks"]:
        # `page` holds another number (also in Marker itself); the id has the page.
        page = item["id"].split("/")[2]
        kind = MARKER_TYPES.get(item["block_type"], "text")
        level = re.search(r"<h([1-6])", item["html"])
        _, _, width, height = document["page_info"][page]["bbox"]
        names = [re.sub("/page/", "_page_", name, count=1).replace("/", "_") for name in item["images"] or {}]
        image = next((images[file] for file in images for name in names if Path(file).stem == name), None)
        blocks.append(_block(int(page) + 1, kind, _box(item["bbox"], width, height), html_text(item["html"]),
                             int(level[1]) if level else 2, image))
    return blocks


def from_mineru(document: dict, images: dict[str, str]) -> list[dict]:
    blocks = []
    for page in document["pages"]:
        for item in page["blocks"]:
            kind = MINERU_TYPES.get(item["type"], "text")
            text = item["content"].strip()
            for file, place in images.items():  # those in tables
                text = text.replace(f'src="{file}"', f'src="{quote(place)}"')
            if kind == "equation" and text:
                text = f"$$\n{text}\n$$"
            notes = [note["content"].strip() for key in ("captions", "footnotes") for note in item.get(key) or []]
            image = images.get(item.get("image_source"))
            blocks.append(_block(page["page_idx"] + 1, kind, [round(value, 4) for value in item["bbox"]],
                                 "\n".join(part for part in [text, *notes] if part), item.get("level") or 2, image,
                                 bool(item.get("continues_prev"))))
    return blocks


def _joined(blocks: list[dict]) -> list[dict]:
    """Without headers and footers, and with a paragraph that goes on in the next column or on the next page
    in one block, before the figures that stand between its parts."""
    found: list[dict] = []
    last = None
    for block in blocks:
        if block["type"] in PAGE_FURNITURE or not (block["text"] or block.get("image")):
            continue
        if last and block.get("continues_previous"):
            before = last["text"]
            last["text"] = before[:-1] + block["text"] if before.endswith("-") else f"{before} {block['text']}"
            last["pages"].append(block["page"])
            continue
        found.append({**block, "pages": [block["page"]]})
        if block["type"] == "text":
            last = found[-1]
        elif block["type"] == "heading":
            last = None
    return found


def _pieces(block: dict) -> list[str]:
    """A long text in parts that end with a line or a sentence. Tables, equations and code stay whole."""
    text = block["text"]
    if len(text) <= CHUNK_CHARACTERS or block["type"] in ("table", "equation", "code"):
        return [text]
    pieces = [""]
    for part in re.split(r"(?<=\n)|(?<=[.!?] )", text):
        if pieces[-1] and len(pieces[-1]) + len(part) > CHUNK_CHARACTERS:
            pieces.append("")
        pieces[-1] += part
    return [piece.strip() for piece in pieces]


def chunks(blocks: list[dict]) -> list[dict]:
    """Neighbouring blocks under one heading, joined up to CHUNK_CHARACTERS."""
    found: list[dict] = []
    path: list[tuple[int, str]] = []
    only_headings = False
    for block in _joined(blocks):
        heading = block["type"] == "heading"
        if heading:
            path = [entry for entry in path if entry[0] < block["level"]] + [(block["level"], block["text"])]
        for piece in _pieces(block):
            text = f"{'#' * block['level']} {piece}" if heading else piece
            full = found and len(found[-1]["text"]) + len(text) > CHUNK_CHARACTERS
            if not found or (not only_headings and (heading or full)):
                found.append({"pages": [], "headings": [], "text": "", "images": []})
                only_headings = True
            chunk = found[-1]
            chunk["text"] = "\n\n".join(part for part in (chunk["text"], text) if part)
            chunk["headings"] = [title for _, title in path]
            chunk["pages"] = sorted({*chunk["pages"], *block["pages"]})
            only_headings = only_headings and heading
        if block.get("image"):
            found[-1]["images"].append(block["image"])
    return found


def render(form: str, blocks: list[dict], source: str, checksum: str) -> str:
    """The text of the file that `form` adds beside the Markdown."""
    if form == "json":
        document = {"schema": 1, "source": source, "source_sha256": checksum, "blocks": blocks}
        return json.dumps(document, ensure_ascii=False, indent=1) + "\n"
    return "".join(json.dumps({"id": f"{checksum[:12]}-{number}", "source": source, **chunk}, ensure_ascii=False) + "\n"
                   for number, chunk in enumerate(chunks(blocks), 1))
