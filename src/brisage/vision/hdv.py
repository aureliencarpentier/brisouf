"""Lecture de la fenêtre d'achat d'une rune à l'hôtel des ventes.

    Rune Vi
    Niv. 1 • Rune de forgemagie
    Prix moyen : 163
    ...
    Lot       Prix
    1          116    ACHETER
    10       1 582    ACHETER
    100     15 938    ACHETER
    1 000  159 998    ACHETER
"""

import re
import statistics
from dataclasses import dataclass, field

from PIL import Image

from brisage.ocr import ocr_boxes

LOT_SIZES = (1, 10, 100, 1000)

# Nombre avec espaces de milliers, en début de texte : l'icône kama qui suit est
# souvent lue comme un caractère parasite (« 116 - », « 238 967 K »).
_NUMBER = r"\d{1,3}(?:[   ]\d{3})*"
_LEADING_NUMBER_RE = re.compile(rf"^\s*({_NUMBER})(?!\d)")
_WHOLE_NUMBER_RE = re.compile(rf"^\s*({_NUMBER})\s*$")
_AVERAGE_RE = re.compile(rf"Prix\s+moyen\s*:?\s*({_NUMBER})(?!\d)", re.IGNORECASE)
_LEVEL_RE = re.compile(r"^\s*Niv\b", re.IGNORECASE)


def _to_int(text: str) -> int:
    return int(re.sub(r"\D", "", text))


@dataclass
class RuneQuote:
    name: str  # tel que lu dans la fenêtre
    average: int | None = None  # « Prix moyen »
    lots: dict[int, int] = field(default_factory=dict)  # taille du lot → prix du lot


def _infer_missing_lots(rows: list[tuple[int | None, int]]) -> list[tuple[int | None, int]]:
    """Complète une taille de lot illisible quand ses voisines n'en laissent qu'une possible.

    Les lots sont affichés par taille croissante ; Vision ignore parfois un « 1 » isolé.
    """
    completed = list(rows)
    for i, (lot, price) in enumerate(rows):
        if lot is not None:
            continue
        low = max((l for l, _ in rows[:i] if l is not None), default=0)
        high = min((l for l, _ in rows[i + 1 :] if l is not None), default=10**9)
        before = sum(1 for l, _ in rows[:i] if l is None)
        after = sum(1 for l, _ in rows[i + 1 :] if l is None)
        between = [s for s in LOT_SIZES if low < s < high]
        # Autant de tailles possibles que de lots illisibles entre les deux voisines.
        if len(between) == before + 1 + after:
            completed[i] = (between[before], price)
    return completed


def read_purchase_window(image: Image.Image) -> RuneQuote | None:
    """Analyse une capture ; None si aucune fenêtre d'achat n'est reconnue."""
    texts = ocr_boxes(image.convert("RGB"))

    # Le nom est le texte juste au-dessus de « Niv. … ».
    level = next(((t, b) for t, b in texts if _LEVEL_RE.match(t)), None)
    if level is None:
        return None
    _, (lx, ly, _lw, lh) = level
    above = [(t, b) for t, b in texts if b[1] < ly and abs(b[0] - lx) < 2 * lh]
    if not above:
        return None
    name = max(above, key=lambda tb: tb[1][1])[0].strip()
    quote = RuneQuote(name)

    for text, _ in texts:
        if m := _AVERAGE_RE.search(text):
            quote.average = _to_int(m[1])

    # Lignes du tableau : sous l'en-tête « Prix », chacune avec un bouton ACHETER.
    header = next((b for t, b in texts if t.strip().lower() == "prix"), None)
    if header is None:
        return quote
    buttons = sorted((b for t, b in texts if "acheter" in t.lower() and b[1] > header[1]), key=lambda b: b[1])
    rows: list[tuple[int | None, int]] = []
    for bx, by, _bw, bh in buttons:
        center = by + bh / 2
        same_row = sorted(
            ((t, b) for t, b in texts if abs(b[1] + b[3] / 2 - center) < bh and b[0] < bx),
            key=lambda tb: tb[1][0],
        )
        numbers = [(t, b) for t, b in same_row if _LEADING_NUMBER_RE.match(t)]
        if not numbers:
            continue
        # Le prix est le nombre le plus à droite, collé au bouton ; le lot est à gauche.
        price_text, _ = numbers[-1]
        price = _to_int(_LEADING_NUMBER_RE.match(price_text)[1])
        lot = None
        if len(numbers) > 1 and (m := _WHOLE_NUMBER_RE.match(numbers[0][0])):
            lot = _to_int(m[1]) if _to_int(m[1]) in LOT_SIZES else None
        rows.append((lot, price))

    for lot, price in _infer_missing_lots(rows):
        if lot is not None:
            quote.lots[lot] = price
    return quote


# --- Prix retenu pour une rune ----------------------------------------------------

PRICE_MODES = {
    "trimmed_mean": "Moyenne des lots (hors valeurs aberrantes)",
    "min_unit": "Prix unitaire le plus bas",
    "lot_1": "Lot de 1",
    "lot_10": "Lot de 10 (prix unitaire)",
    "lot_100": "Lot de 100 (prix unitaire)",
    "average": "Prix moyen",
}
DEFAULT_PRICE_MODE = "trimmed_mean"
# Écart maximal à la médiane des prix unitaires pour qu'un lot compte dans la moyenne.
OUTLIER_TOLERANCE = 0.20


def trimmed_mean(values: list[float]) -> float:
    """Moyenne des valeurs proches de la médiane (à OUTLIER_TOLERANCE près)."""
    median = statistics.median(values)
    close = [v for v in values if abs(v - median) <= OUTLIER_TOLERANCE * median]
    return statistics.mean(close) if close else median


def quote_price(quote: RuneQuote, mode: str = DEFAULT_PRICE_MODE) -> int | None:
    """Prix unitaire d'une rune selon le mode choisi, ou None si l'information manque."""
    if mode == "average":
        return quote.average
    units = [price / lot for lot, price in quote.lots.items()]
    if mode == "trimmed_mean":
        return round(trimmed_mean(units)) if units else None
    if mode == "min_unit":
        return round(min(units)) if units else None
    lot = int(mode.removeprefix("lot_"))
    return round(quote.lots[lot] / lot) if lot in quote.lots else None
