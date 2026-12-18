"""Docling defaults (layout, TableFormer, automatic OCR); picture images saved as files."""

from _common import main


def setup():
    from docling.datamodel.base_models import InputFormat
    from docling.datamodel.pipeline_options import PdfPipelineOptions
    from docling.document_converter import DocumentConverter, PdfFormatOption

    options = PdfPipelineOptions(generate_picture_images=True)
    return DocumentConverter(format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=options)})


def convert(converter, pdf, assets):
    from docling_core.types.doc.base import ImageRefMode

    document = converter.convert(str(pdf)).document
    staged = assets.parent / f".{assets.name}.md"
    document.save_as_markdown(staged, artifacts_dir=assets, image_mode=ImageRefMode.REFERENCED)
    text = staged.read_text(encoding="utf-8").replace(str(assets), assets.name)
    staged.unlink()
    return text


if __name__ == "__main__":
    main(setup, convert)
