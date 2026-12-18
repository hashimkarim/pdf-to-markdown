"""The user's pdf-to-markdown fork (PyMuPDF, pdfplumber, Tesseract, ViT-GPT2 captions).

extract.py reads config/config.yaml relative to the working directory, so the
adapter runs from the checkout named by FORK_DIR.
"""

import os
import sys

from _common import main


def setup():
    fork = os.environ["FORK_DIR"]
    os.chdir(fork)
    sys.path.insert(0, fork)
    import extract
    return extract


def convert(extract, pdf, assets):
    extractor = extract.MarkdownPDFExtractor(str(pdf), output_dir=str(assets))
    text, _ = extractor.extract()
    (assets / f"{pdf.stem}.md").unlink(missing_ok=True)
    if not any(assets.iterdir()):
        assets.rmdir()
    return text.replace(f"{assets}/", f"{assets.name}/")


if __name__ == "__main__":
    main(setup, convert)
