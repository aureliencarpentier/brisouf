"""Analyse des lignes d'achat du chat Dofus.

Format attendu (une ligne par achat) :
    [00:04] 100 x [Corne de Boufton] (2 800 kamas)

Une liste d'achats trop longue pour une seule capture se fait en plusieurs
captures qui se chevauchent : `merge_purchases` écarte les lignes communes.
"""

import re
from dataclasses import dataclass
from difflib import SequenceMatcher

# Espaces possibles comme séparateur de milliers (normal, insécable, fine insécable).
_SPACES = " \u00a0\u202f"

# Lettres que l'OCR confond avec le zéro dans l'heure (dont le « О » cyrillique).
_DIGIT_LOOKALIKES = str.maketrans("OoОо", "0000")

_PURCHASE_RE = re.compile(
    rf"""
    ^[^\w\[]*                                               # bordure parasite de l'OCR
    (?:\[\s*(?P<time>[\dOoОо\s:.]{{3,9}}?)\s*\])?               # [00:04] optionnel
    \s*(?P<qty>\d[\d{_SPACES}]*?)\s*[xX×]\s*              # 100 x
    \[\s*(?P<name>[^\]]+?)\s*\]                           # [Corne de Boufton]
    \s*\(\s*(?P<price>\d[\d{_SPACES}.,]*?)\s*kamas?\s*\)  # (2 800 kamas)
    """,
    re.VERBOSE | re.IGNORECASE,
)


@dataclass
class Purchase:
    quantity: int
    name: str
    price: int  # prix total du lot, en kamas
    time: str | None = None


def _to_int(text: str) -> int:
    return int(re.sub(r"[^\d]", "", text))


def parse_purchase_line(line: str) -> Purchase | None:
    # Ancrée en début de ligne : « [00:05] Joueur : 10 x [Os] (441 kamas) »,
    # un message qui ne fait que citer un objet, n'est pas un achat.
    m = _PURCHASE_RE.search(line)
    if not m:
        return None
    time = m["time"] and re.sub(r"\s", "", m["time"]).replace(".", ":").translate(_DIGIT_LOOKALIKES)
    if time and not re.fullmatch(r"\d{1,2}:\d{2}", time):
        time = None
    return Purchase(
        quantity=_to_int(m["qty"]),
        name=m["name"],
        price=_to_int(m["price"]),
        time=time,
    )


def parse_purchases(lines: list[str] | str) -> list[Purchase]:
    """Analyse un ensemble de lignes et ignore celles qui ne sont pas des achats."""
    if isinstance(lines, str):
        lines = lines.splitlines()
    return [p for line in lines if (p := parse_purchase_line(line))]


def same_purchase(a: Purchase, b: Purchase) -> bool:
    """Même ligne du chat, lue sur deux captures (l'OCR peut varier sur le nom)."""
    if (a.quantity, a.price) != (b.quantity, b.price):
        return False
    if a.time and b.time and a.time != b.time:
        return False
    return SequenceMatcher(None, a.name.casefold(), b.name.casefold()).ratio() >= 0.8


def _overlap(first: list[Purchase], second: list[Purchase]) -> int:
    """Plus grand k tel que les k dernières lignes de `first` soient les k premières de `second`."""
    for k in range(min(len(first), len(second)), 0, -1):
        if all(same_purchase(a, b) for a, b in zip(first[-k:], second[:k])):
            return k
    return 0


def merge_purchases(existing: list[Purchase], new: list[Purchase]) -> tuple[list[Purchase], int]:
    """Ajoute une nouvelle capture aux lignes déjà lues, sans doublon de chevauchement.

    La capture peut prolonger la liste vers le bas comme vers le haut (chat remonté),
    ou être déjà entièrement présente (même capture collée deux fois).
    Renvoie la liste fusionnée et le nombre de lignes ajoutées.
    """
    n = len(new)
    if n and any(
        all(same_purchase(a, b) for a, b in zip(existing[i : i + n], new))
        for i in range(len(existing) - n + 1)
    ):
        return existing, 0
    below, above = _overlap(existing, new), _overlap(new, existing)
    if above > below:
        return new[: n - above] + existing, n - above
    return existing + new[below:], n - below
