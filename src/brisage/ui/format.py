import sys
import unicodedata
from functools import lru_cache

from PySide6.QtGui import QKeySequence

# Capture d'une zone de l'écran vers le presse-papier.
SCREENSHOT_SHORTCUT = "⌘⇧⌃4" if sys.platform == "darwin" else "Win+Maj+S"


def shortcut_text(key: QKeySequence.StandardKey) -> str:
    """Raccourci tel que le système l'affiche : « ⌘V » sur macOS, « Ctrl+V » ailleurs."""
    return QKeySequence(key).toString(QKeySequence.SequenceFormat.NativeText)


_LIGATURES = str.maketrans({"œ": "oe", "æ": "ae"})


@lru_cache(maxsize=None)
def fold(text: str) -> str:
    """Texte comparable sans casse ni accents : « Rune Ré Per Terre » → « rune re per terre »."""
    decomposed = unicodedata.normalize("NFKD", text.casefold().translate(_LIGATURES))
    return "".join(c for c in decomposed if not unicodedata.combining(c))


def kamas(value: int) -> str:
    """1234567 → '1 234 567' (espace fine insécable, comme dans le jeu)."""
    return f"{value:,}".replace(",", "\u202f")


def parse_int(text: str) -> int | None:
    """Garde uniquement les chiffres : « 2 800 » → 2800, « » → None."""
    digits = "".join(c for c in text if c.isdigit())
    return int(digits) if digits else None


_MULTIPLIERS = {"": 1, "k": 1_000, "m": 1_000_000}


def parse_kamas(text: str) -> int | None:
    """« 30 000 », « 30k », « 1,5M » → kamas ; None si illisible."""
    text = "".join(text.casefold().replace("kamas", "").split())
    text = text.replace(" ", "").replace(" ", "")
    if not text:
        return None
    suffix = text[-1] if text[-1] in "km" else ""
    number = text[: len(text) - len(suffix)]
    if suffix:
        try:
            return round(float(number.replace(",", ".")) * _MULTIPLIERS[suffix])
        except ValueError:
            return None
    return int(number) if number.isdigit() else None
