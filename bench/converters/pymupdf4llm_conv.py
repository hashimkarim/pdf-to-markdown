"""PyMuPDF4LLM defaults (layout model and Tesseract OCR when needed), images written."""

from _common import main


def setup():
    import pymupdf4llm
    return pymupdf4llm


def convert(pymupdf4llm, pdf, assets):
    assets.mkdir(parents=True, exist_ok=True)
    text = pymupdf4llm.to_markdown(str(pdf), write_images=True, image_path=str(assets))
    text = text.replace(str(assets), assets.name)
    if not any(assets.iterdir()):
        assets.rmdir()
    return text


if __name__ == "__main__":
    main(setup, convert)
