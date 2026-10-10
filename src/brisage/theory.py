"""Brisage théorique : runes attendues d'un objet selon le coefficient, avec ou sans focus.

Pour chaque ligne d'effet (jet v — moyen, parfait ou pire —, objet de niveau N) :
    poids = v × puissance de l'effet × N × 0,015 + 1
    runes = poids × coefficient / poids de la rune de base
La partie décimale est la chance d'obtenir une rune de plus : on garde l'espérance.
Le brisage ne donne que des runes de base (Rune Fo, jamais Pa ou Ra).

Avec un focus sur une ligne, tout est converti en runes de cette ligne :
    poids = poids de la ligne + ½ × poids des autres lignes

Vérifié sur de vrais brisages (La Bertheuze à 91 %, Coiffennex à 106 %) :
chaque quantité obtenue tombe entre celles du jet minimum et du jet maximum.
"""

import json
from dataclasses import dataclass
from functools import cache
from importlib.resources import files

_LEVEL_FACTOR = 0.015
_FOCUS_OTHERS = 0.5

# Jet de chaque ligne de l'objet crafté.
ROLLS = {"moyen": "Jet moyen", "max": "Jet parfait", "min": "Pire jet"}
DEFAULT_ROLL = "moyen"


@dataclass(frozen=True)
class EffectLine:
    label: str  # « Force », « % Résistance Feu »
    rune: str  # rune de base obtenue
    low: int
    high: int
    power: float  # poids d'un point de l'effet
    rune_amount: int  # points apportés par la rune de base (Rune Vi : 5)

    @property
    def rune_weight(self) -> float:
        return self.power * self.rune_amount

    def roll(self, mode: str = DEFAULT_ROLL) -> float:
        """Valeur de la ligne pour un mode de `ROLLS`."""
        return {"min": self.low, "max": self.high, "moyen": (self.low + self.high) / 2}[mode]

    def weight(self, level: int, roll: float | str = DEFAULT_ROLL) -> float:
        """Poids de la ligne à 100 %, pour une valeur de jet ou un mode de `ROLLS`."""
        if isinstance(roll, str):
            roll = self.roll(roll)
        return roll * self.power * level * _LEVEL_FACTOR + 1


@dataclass(frozen=True)
class Item:
    name: str
    level: int
    type: str
    lines: tuple[EffectLine, ...]

    def runes(self, coefficient: float, focus: str | None = None, roll: str = DEFAULT_ROLL) -> dict[str, float]:
        """Nombre de runes attendu par rune ; `focus` est le nom d'une rune de l'objet."""
        rate = coefficient / 100
        if focus is None:
            result: dict[str, float] = {}
            for line in self.lines:
                result[line.rune] = result.get(line.rune, 0) + line.weight(self.level, roll) * rate / line.rune_weight
            return result
        focused = [line for line in self.lines if line.rune == focus]
        if not focused:
            raise ValueError(f"{focus} ne fait pas partie de {self.name}")
        weight = sum(
            line.weight(self.level, roll) * (1 if line.rune == focus else _FOCUS_OTHERS) for line in self.lines
        )
        return {focus: weight * rate / focused[0].rune_weight}

    def focus_options(self) -> list[str]:
        return list(dict.fromkeys(line.rune for line in self.lines))


def runes_value(runes: dict[str, float], prices: dict[str, int]) -> float:
    return sum(count * prices.get(rune, 0) for rune, count in runes.items())


def break_even_coefficient(cost: float, value_at_100: float) -> float | None:
    """Coefficient à partir duquel le brisage rembourse le coût (la valeur est proportionnelle)."""
    return cost / value_at_100 * 100 if value_at_100 > 0 else None


@cache
def _rune_effects() -> dict[str, dict]:
    return json.loads(files("brisage.data").joinpath("rune_effects.json").read_text(encoding="utf-8"))


@cache
def _items_data() -> dict:
    return json.loads(files("brisage.data").joinpath("items.json").read_text(encoding="utf-8"))


@cache
def items() -> dict[str, Item]:
    effects = _rune_effects()
    result = {}
    for raw in _items_data()["items"]:
        lines = []
        for effect_id, low, high in raw["effects"]:
            e = effects[str(effect_id)]
            lines.append(EffectLine(e["label"], e["rune"], low, high, e["power"], e["amount"]))
        result[raw["name"]] = Item(raw["name"], raw["level"], raw["type"], tuple(lines))
    return result


def game_version() -> str | None:
    return _items_data().get("game_version")
