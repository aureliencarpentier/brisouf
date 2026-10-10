"""Liste des runes de forgemagie (noms français, issus de DofusDB)."""

import json
from functools import cache
from importlib.resources import files


@cache
def rune_names() -> list[str]:
    return json.loads(files("brisage.data").joinpath("runes.json").read_text(encoding="utf-8"))


def _normalize(name: str) -> str:
    return " ".join(name.casefold().split())


def match_rune_name(name: str, extra: list[str] = ()) -> str | None:
    """Nom officiel correspondant au texte lu, ou None.

    Correspondance exacte (à la casse et aux espaces près) : des runes comme
    « Rune Pa Vi » et « Rune Ra Vi » ne diffèrent que d'une lettre.
    """
    wanted = _normalize(name)
    return next((n for n in [*rune_names(), *extra] if _normalize(n) == wanted), None)
