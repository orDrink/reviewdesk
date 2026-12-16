"""Offline recognizers. Executed in the optional OCR environment, never in the UI."""
from base64 import b64decode
from functools import lru_cache
from io import BytesIO
import json
from pathlib import Path
import sys


@lru_cache(maxsize=1)
def formula_model():
    import rapid_latex_ocr
    models = Path(rapid_latex_ocr.__file__).parent / "models"
    # With explicit paths there is no implicit download if the installation is incomplete.
    return rapid_latex_ocr.LaTeXOCR(
        image_resizer_path=models / "image_resizer.onnx", encoder_path=models / "encoder.onnx",
        decoder_path=models / "decoder.onnx", tokenizer_json=models / "tokenizer.json",
    )


@lru_cache(maxsize=1)
def page_model():
    from rapidocr_onnxruntime import RapidOCR
    return RapidOCR(intra_op_num_threads=3, inter_op_num_threads=1)


def recognize(kind, png):
    if kind == "probe":
        page_model()
        formula_model()
        return "ready"
    if kind == "scan":
        rows, _ = page_model()(png)
        return "\n".join(text for _, text, confidence in rows or [] if float(confidence) >= .65)
    if kind != "formula":
        raise ValueError
    from PIL import Image, ImageOps
    with Image.open(BytesIO(png)) as image:
        candidates = []
        # Two resolutions reveal unstable tokens, especially signs and indices.
        for height in (56, 104):
            scale = min(1, height / image.height, 660 / image.width)
            resized = image.resize((max(1, round(image.width * scale)), max(1, round(image.height * scale))))
            buffer = BytesIO()
            ImageOps.expand(resized, border=8, fill="white").save(buffer, "PNG")
            latex, _ = formula_model()(buffer.getvalue())
            candidates.append(latex.strip().replace("\n", " "))
    return "\n".join(candidates)


if __name__ == "__main__":
    for raw in sys.stdin.buffer:
        try:
            request = json.loads(raw)
            result = recognize(request["kind"], b64decode(request["png"], validate=True))
        except Exception:
            result = ""
        print(json.dumps({"text": result[:50000]}), flush=True)

