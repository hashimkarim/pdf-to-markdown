"""Microsoft MarkItDown, default PDF converter (no plugins, no LLM)."""

from _common import main


def setup():
    from markitdown import MarkItDown
    return MarkItDown()


def convert(md, pdf, assets):
    return md.convert(str(pdf)).text_content


if __name__ == "__main__":
    main(setup, convert)
