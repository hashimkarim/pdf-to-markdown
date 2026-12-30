"""Portable Markdown assets and rollback-safe publication, without Marker imports."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import tempfile
from datetime import datetime, timezone
from urllib.parse import quote, unquote, urlsplit

import blocks

IMAGE_REF_RE = re.compile(r"!\[([^\]]*)\]\(\s*(?:<([^>\n]*)>|((?:[^()\n]|\([^()\n]*\))+))\s*\)")
# In a table, where Markdown images do not work.
HTML_IMAGE_RE = re.compile(r'(<img\b[^>]*?\bsrc=")([^"]*)')
CENTERED_RE = re.compile(r'<div style="text-align: center;">(.*?)</div>')
ONLY_IMAGE_RE = re.compile(r'<img src="([^"]*)"[^>]*>')
TABLE_STYLE_RE = re.compile(r"(<(?:table|th|td)\b[^>]*?)(?: border=1)? style='[^']*'")
BROKEN_SUP_RE = re.compile(r"<sup>&</sup>lt;sup>([^<\n]+)</sup>")
DUPLICATE_TABLE_SEPARATOR_RE = re.compile(r"(?m)^(\|[-:| ]+\|)\n(?:\1\n)+")


def without_styles(text: str) -> str:
    """The Markdown of PaddleOCR-VL without the HTML that only makes it look nice."""
    def centered(match: re.Match[str]) -> str:
        image = ONLY_IMAGE_RE.fullmatch(match[1].strip())
        return f"![](<{image[1]}>)" if image else match[1]

    return TABLE_STYLE_RE.sub(r"\1", CENTERED_RE.sub(centered, text))


def copy_markdown(src_md: Path, dest_md: Path, placed: dict[str, str] | None = None) -> int:
    """Copy only referenced local images, keeping destinations relative and valid.

    `placed` gets where each image went, by its path beside the source.
    """
    text = src_md.read_text(encoding="utf-8")
    root = src_md.parent.resolve()
    assets = dest_md.parent / f"{dest_md.stem}_assets"
    copied: dict[Path, str] = {}
    names: set[str] = set()

    def copy(source: Path) -> str:
        if source not in copied:
            assets.mkdir(parents=True, exist_ok=True)
            name = source.name
            number = 1
            while name.casefold() in names:
                name = f"{source.stem}_{number}{source.suffix}"
                number += 1
            names.add(name.casefold())
            shutil.copy2(source, assets / name)
            copied[source] = f"{assets.name}/{name}"
        return copied[source]

    def replace(match: re.Match[str]) -> str:
        alt, angle, plain = match.groups()
        target = (angle if angle is not None else plain).strip()
        if target.startswith("#") or urlsplit(target).scheme in {"http", "https", "data"}:
            return match.group(0)
        source = (root / unquote(target)).resolve()
        if not source.is_relative_to(root):
            raise ValueError(f"image escapes the conversion directory: {target}")
        if not source.is_file():
            raise FileNotFoundError(f"missing extracted image: {target}")
        return f"![{alt}](<{quote(copy(source), safe='/() -_.')}>)"

    def replace_html(match: re.Match[str]) -> str:
        # The model may have made up the name, which is no reason to fail.
        source = (root / unquote(match[2])).resolve()
        if urlsplit(match[2]).scheme or not source.is_relative_to(root) or not source.is_file():
            return match[0]
        return match[1] + quote(copy(source))

    dest_md.parent.mkdir(parents=True, exist_ok=True)
    text = IMAGE_REF_RE.sub(replace, text)
    text = HTML_IMAGE_RE.sub(replace_html, text)
    text = BROKEN_SUP_RE.sub(r"<sup>\1</sup>", text)
    text = DUPLICATE_TABLE_SEPARATOR_RE.sub(r"\1\n", text)
    dest_md.write_text(text, encoding="utf-8")
    if placed is not None:
        placed.update((source.relative_to(root).as_posix(), target) for source, target in copied.items())
    return len(copied)


def source_checksum(pdf: Path) -> str:
    digest = hashlib.sha256()
    with pdf.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def previous_format(dest_md: Path) -> str | None:
    """The format that the last conversion added beside the Markdown."""
    try:
        return json.loads(dest_md.with_suffix(".source.json").read_text(encoding="utf-8"))["settings"].get("format")
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None


def publish_output(src_md: Path, dest_md: Path, pdf: Path, settings: dict, read_blocks=None) -> int:
    """Prepare everything before replacing old output; restore it on a write failure.

    With `settings["format"]`, `read_blocks` gives the blocks for the file beside the Markdown.
    """
    dest_md.parent.mkdir(parents=True, exist_ok=True)
    targets = (dest_md, dest_md.parent / f"{dest_md.stem}_assets",
               dest_md.with_suffix(".source.json"),
               # One of an earlier conversion would no longer fit the Markdown.
               *(dest_md.with_suffix(blocks.SUFFIXES[form])
                 for form in dict.fromkeys((settings.get("format"), previous_format(dest_md))) if form in blocks.SUFFIXES))
    for index, target in enumerate(targets):
        if target.is_symlink():
            raise ValueError(f"refusing to replace a symlink output: {target}")
        if target.exists() and (target.is_dir() if index != 1 else not target.is_dir()):
            raise ValueError(f"unexpected output type: {target}")
    with tempfile.TemporaryDirectory(prefix=".marker-publish-", dir=dest_md.parent) as tmp:
        stage = Path(tmp)
        staged_md = stage / dest_md.name
        images: dict[str, str] = {}
        count = copy_markdown(src_md, staged_md, images)
        checksum = source_checksum(pdf)
        try:
            relative_pdf = Path(os.path.relpath(pdf, dest_md.parent)).as_posix()
        except ValueError:  # Different Windows drives: retain identity without leaking a home path.
            relative_pdf = None
        record = {
            "schema": 1, "source_pdf": relative_pdf, "source_filename": pdf.name,
            "source_sha256": checksum,
            "converted_at": datetime.now(timezone.utc).isoformat(),
            "settings": settings, "quality_check": "not-reviewed",
        }
        (stage / targets[2].name).write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
        if read_blocks:
            form = settings["format"]
            (stage / dest_md.with_suffix(blocks.SUFFIXES[form]).name).write_text(
                blocks.render(form, read_blocks(images), pdf.name, checksum), encoding="utf-8")
        saved: list[tuple[Path, Path]] = []
        published: list[Path] = []
        try:
            for index, target in enumerate(targets):
                if target.exists():
                    old = stage / f"previous-{index}"
                    target.rename(old)
                    saved.append((old, target))
            for target in targets:
                replacement = stage / target.name
                if replacement.exists():
                    replacement.rename(target)
                    published.append(target)
        except OSError:
            for target in reversed(published):
                if target.is_dir():
                    shutil.rmtree(target)
                else:
                    target.unlink()
            for old, target in saved:
                old.rename(target)
            raise
    return count
