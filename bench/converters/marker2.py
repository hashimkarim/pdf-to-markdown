"""Marker 2.x through its Python API. MARKER_MODE: no_ocr | fast | balanced | vllm.

MARKER_CONFIG optionally adds Marker config keys as JSON, e.g. {"ocr_inline_math": true}.
"""

import json
import os

from _common import main


def setup():
    from marker.config.parser import ConfigParser
    from marker.models import create_model_dict

    mode = os.environ["MARKER_MODE"]
    in_process = mode in ("no_ocr", "fast")
    models = create_model_dict(load_indra=mode != "vllm", no_server=in_process)
    config = {"output_format": "markdown", "mode": mode, "disable_tqdm": True}
    config.update(json.loads(os.environ.get("MARKER_CONFIG", "{}")))
    parser = ConfigParser(config)
    converter = parser.get_converter_cls()(
        config=parser.generate_config_dict(),
        artifact_dict=models,
        processor_list=parser.get_processors(),
        renderer=parser.get_renderer(),
    )
    return converter


def convert(converter, pdf, assets):
    from marker.output import text_from_rendered

    text, _, images = text_from_rendered(converter(str(pdf)))
    if images:
        assets.mkdir(parents=True, exist_ok=True)
        for name, image in images.items():
            image.save(assets / name)
            text = text.replace(f"]({name})", f"]({assets.name}/{name})")
    return text


if __name__ == "__main__":
    main(setup, convert)
