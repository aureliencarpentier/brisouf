"""OCR via Apple Vision (macOS uniquement)."""

from PIL import Image, ImageOps
from ocrmac import ocrmac


def ocr_boxes(image: Image.Image) -> list[tuple[str, tuple[float, float, float, float]]]:
    """Textes reconnus avec leur boîte (x, y, w, h) en pixels, origine en haut à gauche."""
    image = image.convert("RGB")
    results = ocrmac.OCR(
        image, language_preference=["fr-FR"], recognition_level="accurate"
    ).recognize()
    W, H = image.size
    return [
        (text, (x * W, (1 - y - h) * H, w * W, h * H))
        for text, _conf, (x, y, w, h) in results
    ]


def ocr_lines(image: Image.Image) -> list[str]:
    """Renvoie les lignes de texte de l'image, de haut en bas.

    Vision peut découper une ligne en plusieurs fragments : on les regroupe
    lorsqu'ils sont à la même hauteur.
    """
    image = image.convert("RGB")
    # Les petites captures de chat sont mieux reconnues une fois agrandies.
    if image.height < 400:
        factor = 2
        image = image.resize((image.width * factor, image.height * factor), Image.LANCZOS)

    results = ocrmac.OCR(
        image, language_preference=["fr-FR"], recognition_level="accurate"
    ).recognize()

    # bbox = (x, y, w, h) normalisés, origine en bas à gauche.
    fragments = sorted(
        ((text, x, y + h / 2, h) for text, _conf, (x, y, _w, h) in results),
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
