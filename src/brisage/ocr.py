"""OCR : Apple Vision sur macOS, RapidOCR (PP-OCRv6, français) ailleurs."""

import sys
from functools import cache

from PIL import Image, ImageOps

Fragment = tuple[str, tuple[float, float, float, float]]


def _recognize_vision(image: Image.Image) -> list[Fragment]:
    from ocrmac import ocrmac

    results = ocrmac.OCR(
        image, language_preference=["fr-FR"], recognition_level="accurate"
    ).recognize()
    return [(text, bbox) for text, _conf, bbox in results]


@cache
def _rapidocr_engine():
    # Chargé à la première lecture : l'initialisation prend du temps, et les
    # modèles sont téléchargés au tout premier lancement.
    from rapidocr import RapidOCR
    from rapidocr.utils.typings import ModelType, OCRVersion

    return RapidOCR(params={
        "Global.log_level": "error",
        "Global.use_cls": False,  # le texte du jeu n'est jamais tourné
        "Det.ocr_version": OCRVersion.PPOCRV6,
        "Det.model_type": ModelType.SMALL,  # tiny rate l'HDV, medium est trop lent
        "Det.lang_type": "fr",
        "Rec.ocr_version": OCRVersion.PPOCRV6,
        "Rec.model_type": ModelType.SMALL,
        "Rec.lang_type": "fr",
    })


def _recognize_rapidocr(image: Image.Image) -> list[Fragment]:
    import numpy as np

    pixels = np.asarray(image)[:, :, ::-1].copy()  # RGB → BGR
    result = _rapidocr_engine()(pixels)
    if result.boxes is None:
        return []
    H, W = pixels.shape[:2]
    fragments = []
    for box, text in zip(result.boxes, result.txts):
        x0, y0 = box.min(axis=0)
        x1, y1 = box.max(axis=0)
        fragments.append((text, (float(x0 / W), float(1 - y1 / H), float((x1 - x0) / W), float((y1 - y0) / H))))
    return fragments


def _recognize(image: Image.Image) -> list[Fragment]:
    """Fragments de texte avec leur boîte (x, y, w, h) normalisée, origine en bas à gauche."""
    if sys.platform == "darwin":
        return _recognize_vision(image)
    return _recognize_rapidocr(image)


def ocr_boxes(image: Image.Image) -> list[Fragment]:
    """Textes reconnus avec leur boîte (x, y, w, h) en pixels, origine en haut à gauche."""
    image = image.convert("RGB")
    W, H = image.size
    return [
        (text, (x * W, (1 - y - h) * H, w * W, h * H))
        for text, (x, y, w, h) in _recognize(image)
    ]


def ocr_lines(image: Image.Image) -> list[str]:
    """Renvoie les lignes de texte de l'image, de haut en bas.

    L'OCR peut découper une ligne en plusieurs fragments : on les regroupe
    lorsqu'ils sont à la même hauteur.
    """
    image = image.convert("RGB")
    # Les petites captures de chat sont mieux reconnues une fois agrandies.
    if image.height < 400:
        factor = 2
        image = image.resize((image.width * factor, image.height * factor), Image.LANCZOS)

    # bbox = (x, y, w, h) normalisés, origine en bas à gauche.
    fragments = sorted(
        ((text, x, y + h / 2, h) for text, (x, y, _w, h) in _recognize(image)),
        key=lambda f: -f[2],
    )
    lines: list[list[tuple[str, float]]] = []
    last_center = last_height = None
    for text, x, center, height in fragments:
        if lines and abs(center - last_center) < min(height, last_height) / 2:
            lines[-1].append((text, x))
        else:
            lines.append([(text, x)])
            last_center, last_height = center, height
    return [" ".join(t for t, _ in sorted(line, key=lambda f: f[1])) for line in lines]


def ocr_file(path: str) -> list[str]:
    with Image.open(path) as img:
        return ocr_lines(ImageOps.exif_transpose(img))
