"""Analyse de la fenêtre « Résultat du concassage ».

Chaque ligne de la fenêtre correspond à un objet détruit :
    [icône + nombre]  Nom de l'objet   91 %   [rune+qté] [rune+qté] ...

Les cases de runes sont repérées à leur couleur de fond, les quantités sont
isolées (chiffres blancs) puis lues ensemble par Apple Vision, et le nom et le
coefficient viennent d'un OCR de la fenêtre entière.
"""

import hashlib
import re
from dataclasses import dataclass

import cv2
import numpy as np
from PIL import Image

from brisage.ocr import ocr_boxes

SLOT_COLOR = np.array([53, 55, 83])
SLOT_COLOR_TOLERANCE = 8  # somme des écarts absolus sur R, G, B
ICON_SIZE = 64  # taille normalisée des icônes pour la comparaison
REFERENCE_SLOT_SIZE = 64  # taille d'une case de rune sur un écran Retina
MIN_RELIABLE_SLOT_SIZE = 36  # en dessous, les chiffres font moins de 10 px

# Proportions mesurées sur une case de 64 px : chiffres de 17 px de haut, en haut à gauche.
_DIGIT_MIN_H, _DIGIT_MAX_H = 0.20, 0.36
_DIGIT_MAX_TOP = 0.40
_DIGIT_MARGIN = 0.08  # contour sombre autour des chiffres, exclu de la comparaison d'icônes
# Les chiffres sont d'un blanc pur ; les parties blanches des icônes (coquille,
# reflets) sont légèrement grises ou crème (≈ 205-216). Une fois la capture
# redimensionnée, les chiffres restent au-dessus de ≈ 232 : seuil au milieu
# de la plage sans erreur (218-230) mesurée sur les captures de test.
_DIGIT_MIN_WHITE = 224  # moyenne, sur la composante, du canal le plus faible

_COEF_RE = re.compile(r"(\d+)\s*%")
# Confusions fréquentes de l'OCR sur des chiffres isolés.
_DIGIT_LOOKALIKES = str.maketrans("OoCcDQlIi|SsZzBgq", "00000011115522899")


@dataclass
class RuneSlot:
    box: tuple[int, int, int, int]  # x, y, w, h dans l'image analysée
    icon: np.ndarray  # ICON_SIZE × ICON_SIZE × 3, uint8
    icon_mask: np.ndarray  # pixels utilisables pour la comparaison (hors quantité)
    quantity: int | None = None
    rune_name: str | None = None  # renseigné par la bibliothèque d'icônes


@dataclass
class ConcassageRow:
    slots: list[RuneSlot]
    item_name: str | None = None
    coefficient: int | None = None
    item_count: int | None = None
    # Cases trop petites dans la capture : quantités peu fiables, à vérifier.
    low_resolution: bool = False


@dataclass
class _Glyphs:
    """Chiffres blancs isolés dans une zone, prêts à être lus."""

    bitmap: np.ndarray  # bool, recadré sur les chiffres
    box: tuple[int, int, int, int]  # x, y, w, h dans l'image analysée
    count: int  # nombre de chiffres séparés, pour valider la lecture


def _white_mask(rgb: np.ndarray) -> np.ndarray:
    mn, mx = rgb.min(axis=2), rgb.max(axis=2)
    return (mn > 200) & (mx - mn < 40)


def _find_slots(rgb: np.ndarray) -> list[tuple[int, int, int, int]]:
    mask = (np.abs(rgb - SLOT_COLOR).sum(axis=2) <= SLOT_COLOR_TOLERANCE).astype(np.uint8)
    n, _, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    boxes = []
    for x, y, w, h, area in stats[1:]:
        square = abs(w - h) <= max(3, 0.08 * w)
        if w >= 24 and square and area >= 0.25 * w * h:
            boxes.append((int(x), int(y), int(w), int(h)))
    return boxes


def _group_rows(boxes: list[tuple[int, int, int, int]]) -> list[list[tuple[int, int, int, int]]]:
    rows: list[list[tuple[int, int, int, int]]] = []
    for box in sorted(boxes, key=lambda b: b[1] + b[3] / 2):
        cy = box[1] + box[3] / 2
        if rows and abs(cy - (rows[-1][0][1] + rows[-1][0][3] / 2)) < box[3] / 2:
            rows[-1].append(box)
        else:
            rows.append([box])
    return [sorted(r) for r in rows]


def _extract_digits(rgb: np.ndarray, region: tuple[int, int, int, int], digit_h: float) -> _Glyphs | None:
    """Chiffres blancs (hauteur ≈ digit_h) situés dans le haut de la zone."""
    x0, y0, w, h = region
    slot_h = digit_h / 0.27
    zone = rgb[y0 : y0 + h, x0 : x0 + w]
    white = _white_mask(zone).astype(np.uint8)
    n, labels, stats, _ = cv2.connectedComponentsWithStats(white, connectivity=8)
    whiteness = np.bincount(labels.ravel(), weights=zone.min(axis=2).ravel(), minlength=n) / np.maximum(stats[:, 4], 1)

    # Regroupe les morceaux superposés horizontalement : un chiffre peut être
    # coupé en plusieurs composantes après redimensionnement.
    groups: list[list[int]] = []  # indices de composantes
    for k in sorted(range(1, n), key=lambda k: stats[k][0]):
        if stats[k][1] > _DIGIT_MAX_TOP * slot_h or stats[k][4] < 3 or whiteness[k] < _DIGIT_MIN_WHITE:
            continue
        x, _, cw, _, _ = stats[k]
        if groups and x < max(stats[j][0] + stats[j][2] for j in groups[-1]) - 1:
            groups[-1].append(k)
        else:
            groups.append([k])

    def extent(group):
        top = min(stats[k][1] for k in group)
        return top, max(stats[k][1] + stats[k][3] for k in group) - top

    groups = [g for g in groups if _DIGIT_MIN_H * slot_h <= extent(g)[1] <= _DIGIT_MAX_H * slot_h]
    if not groups:
        return None
    # Écarte les éclats blancs de l'icône : un chiffre fait presque toute la hauteur.
    hmax = max(extent(g)[1] for g in groups)
    groups = [g for g in groups if extent(g)[1] >= 0.7 * hmax]
    bitmap = np.isin(labels, [k for g in groups for k in g])
    ys, xs = np.where(bitmap)
    bx, by = xs.min(), ys.min()
    return _Glyphs(
        bitmap[by : ys.max() + 1, bx : xs.max() + 1],
        (x0 + int(bx), y0 + int(by), int(xs.max() - bx + 1), int(ys.max() - by + 1)),
        len(groups),
    )


def _read_numbers(glyphs: list[_Glyphs]) -> list[int | None]:
    """Lit plusieurs nombres d'un coup, empilés un par ligne.

    Vision lit mal un chiffre isolé ou un nombre posé sur une icône ; une fois
    nettoyés et empilés sur fond blanc, ils sont lus de façon fiable. Chaque
    nombre est écrit deux fois sur sa ligne (« 1 » → « 1 1 ») : Vision ignore
    souvent un « 1 » seul, et les deux lectures doivent concorder.

    Les nombres non lus sont relus avec un trait épaissi d'un pixel vers la
    droite : sur une capture réduite, un chiffre posé sur une icône claire n'a
    parfois qu'un pixel d'épaisseur et Vision saute sa ligne. (Épaissir aussi
    vers le bas fait lire « 6 » comme « 9 ».)
    """
    numbers = _read_stack(glyphs)
    missing = [i for i, n in enumerate(numbers) if n is None]
    kernel = np.ones((1, 2), np.uint8)
    thick = [
        _Glyphs(cv2.dilate(glyphs[i].bitmap.astype(np.uint8), kernel).astype(bool), glyphs[i].box, glyphs[i].count)
        for i in missing
    ]
    for i, number in zip(missing, _read_stack(thick)):
        numbers[i] = number
    return numbers


def _read_stack(glyphs: list[_Glyphs]) -> list[int | None]:
    if not glyphs:
        return []
    height = max(g.bitmap.shape[0] for g in glyphs)
    width = max(g.bitmap.shape[1] for g in glyphs)
    gap = height
    space = height  # entre les deux copies : Vision y voit deux mots
    canvas = np.full(((height + gap) * len(glyphs) + gap, 2 * width + space + 2 * gap), 255, np.uint8)
    for i, g in enumerate(glyphs):
        y = gap + i * (height + gap)
        h, w = g.bitmap.shape
        for x in (gap, gap + w + space):
            canvas[y : y + h, x : x + w][g.bitmap] = 0
    scale = max(1, round(40 / height))
    image = Image.fromarray(canvas)
    image = image.resize((image.width * scale, image.height * scale), Image.LANCZOS)

    # Chaque texte lu est rattaché à la ligne du canevas qui contient son centre.
    texts: list[list[tuple[float, str]]] = [[] for _ in glyphs]
    for text, (x, y, _w, h) in ocr_boxes(image):
        index = int((y + h / 2) / scale // (height + gap))
        if 0 <= index < len(glyphs):
            texts[index].append((x, text))

    numbers: list[int | None] = []
    for g, parts in zip(glyphs, texts):
        text = "".join(t for _, t in sorted(parts))
        digits = re.sub(r"\D", "", text.translate(_DIGIT_LOOKALIKES))
        # Un chiffre mal lu (« 1C » pour 10) ou manquant donne deux moitiés
        # différentes : mieux vaut une case vide à corriger qu'une quantité fausse.
        first, second = digits[: g.count], digits[g.count :]
        numbers.append(int(first) if len(digits) == 2 * g.count and first == second else None)
    return numbers


def _normalized_icon(rgb: np.ndarray, box, digits: _Glyphs | None) -> tuple[np.ndarray, np.ndarray]:
    x, y, w, h = box
    icon = cv2.resize(rgb[y : y + h, x : x + w].astype(np.uint8), (ICON_SIZE, ICON_SIZE), interpolation=cv2.INTER_AREA)
    mask = np.ones((ICON_SIZE, ICON_SIZE), bool)
    if digits:
        dx, dy, dw, dh = digits.box
        m = _DIGIT_MARGIN * w
        sx, sy = ICON_SIZE / w, ICON_SIZE / h
        x0, y0 = int((dx - x - m) * sx), int((dy - y - m) * sy)
        x1, y1 = int(np.ceil((dx - x + dw + m) * sx)), int(np.ceil((dy - y + dh + m) * sy))
        mask[max(0, y0) : y1, max(0, x0) : x1] = False
    return icon, mask


def analyze(image: Image.Image) -> list[ConcassageRow]:
    """Analyse une capture ; renvoie une ligne par objet détruit (vide si aucune fenêtre)."""
    image = image.convert("RGB")
    rgb = np.asarray(image).astype(np.int16)
    rows_boxes = _group_rows(_find_slots(rgb))
    if not rows_boxes:
        return []

    # Ramène les cases à leur taille de référence (écran Retina) : les chiffres
    # trop petits ou rééchantillonnés ne sont plus purement blancs.
    slot_h = int(np.median([b[3] for row in rows_boxes for b in row]))
    low_resolution = slot_h < MIN_RELIABLE_SLOT_SIZE
    if abs(slot_h - REFERENCE_SLOT_SIZE) > 2:
        scale = REFERENCE_SLOT_SIZE / slot_h
        image = image.resize((round(image.width * scale), round(image.height * scale)), Image.LANCZOS)
        rgb = np.asarray(image).astype(np.int16)
        rows_boxes = _group_rows(_find_slots(rgb))

    rows: list[ConcassageRow] = []
    glyphs: list[_Glyphs | None] = []
    for boxes in rows_boxes:
        slots = []
        for box in boxes:
            digits = _extract_digits(rgb, box, 0.27 * box[3])
            icon, mask = _normalized_icon(rgb, box, digits)
            slots.append(RuneSlot(box, icon, mask))
            glyphs.append(digits)
        rows.append(ConcassageRow(slots, low_resolution=low_resolution))

    # Nom et coefficient : texte à gauche de la première rune, à hauteur de la ligne.
    texts = ocr_boxes(image)
    for row in rows:
        fx, fy, _fw, fh = row.slots[0].box
        name_parts = []
        for text, (tx, ty, tw, th) in sorted(texts, key=lambda t: t[1][0]):
            if not (fy <= ty + th / 2 <= fy + fh) or tx + tw > fx:
                continue
            if m := _COEF_RE.search(text):
                row.coefficient = int(m[1])
            elif re.search(r"[A-Za-zÀ-ÿ]{2}", text):
                name_parts.append((tx, text))
        if name_parts:
            row.item_name = " ".join(t for _, t in name_parts).strip()
            # Le nombre d'objets est écrit sur l'icône de l'objet, à gauche du nom.
            name_x = min(x for x, _ in name_parts)
            band_y = max(0, fy - fh // 4)
            region = (0, band_y, int(name_x), int(fh * 1.5))
            row_glyphs = _extract_digits(rgb, region, 0.27 * fh)
        else:
            row_glyphs = None
        glyphs.append(row_glyphs)

    present = [g for g in glyphs if g is not None]
    values = iter(_read_numbers(present))
    numbers = [next(values) if g is not None else None for g in glyphs]

    slots = [s for row in rows for s in row.slots]
    for slot, digits, number in zip(slots, glyphs, numbers):
        # Le jeu n'affiche pas de quantité pour une rune obtenue en un seul exemplaire.
        slot.quantity = 1 if digits is None else number
    for row, number in zip(rows, numbers[len(slots) :]):
        row.item_count = number

    # Au-delà de six runes, la liste d'un objet continue sur une ligne suivante,
    # collée à la précédente et sans nom ni coefficient : on la rattache à l'objet du dessus.
    merged: list[ConcassageRow] = []
    for row in rows:
        _, y, _, h = row.slots[0].box
        _, prev_y, _, prev_h = merged[-1].slots[-1].box if merged else (0, 0, 0, 0)
        continues = merged and y - (prev_y + prev_h) < 0.5 * h
        if continues and row.item_name is None and row.coefficient is None:
            merged[-1].slots.extend(row.slots)
        else:
            merged.append(row)
    return merged


def result_signature(image: Image.Image) -> bytes | None:
    """Empreinte rapide des runes affichées, ou None si aucune fenêtre de résultat.

    Sert à la surveillance automatique : l'empreinte change à chaque nouveau
    résultat, sans lancer l'OCR.
    """
    rgb = np.asarray(image.convert("RGB")).astype(np.int16)
    boxes = _find_slots(rgb)
    if not boxes:
        return None
    digest = hashlib.sha1()
    for x, y, w, h in sorted(boxes, key=lambda b: (b[1] // 8, b[0])):
        thumb = cv2.resize(rgb[y : y + h, x : x + w].astype(np.uint8), (8, 8), interpolation=cv2.INTER_AREA)
        digest.update((thumb // 32).tobytes())
    return digest.digest()
