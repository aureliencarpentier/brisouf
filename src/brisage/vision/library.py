"""Reconnaissance des icônes de runes par comparaison à des modèles appris.

La première fois qu'une icône est rencontrée, l'utilisateur la nomme ; elle
est alors enregistrée comme modèle et reconnue automatiquement ensuite.
"""

import cv2
import numpy as np

from brisage.db import Database
from brisage.vision.concassage import ConcassageRow, RuneSlot

# Certaines runes ne diffèrent que par quelques reflets de couleur (≥ 10 pixels
# nettement différents), alors qu'une même rune capturée à une autre échelle
# n'en a aucun après un léger flou.
_STRONG_DIFF = 40
MATCH_MAX_PIXELS = 3


def icon_distance(a: RuneSlot, b: RuneSlot) -> int:
    """Nombre de pixels nettement différents, hors zones masquées par les quantités."""
    mask = a.icon_mask & b.icon_mask
    blur_a = cv2.GaussianBlur(a.icon, (3, 3), 0).astype(np.int16)
    blur_b = cv2.GaussianBlur(b.icon, (3, 3), 0).astype(np.int16)
    diff = np.abs(blur_a - blur_b).max(axis=2)
    return int((diff[mask] > _STRONG_DIFF).sum())


class RuneLibrary:
    def __init__(self, db: Database):
        self.db = db
        self.templates: list[tuple[str, RuneSlot]] = [
            (name, RuneSlot((0, 0, 0, 0), icon, mask)) for name, icon, mask in db.rune_templates()
        ]

    def identify(self, slot: RuneSlot) -> str | None:
        best_name, best = None, MATCH_MAX_PIXELS + 1
        for name, template in self.templates:
            d = icon_distance(slot, template)
            if d < best:
                best_name, best = name, d
        return best_name

    def identify_rows(self, rows: list[ConcassageRow]) -> None:
        for row in rows:
            for slot in row.slots:
                slot.rune_name = self.identify(slot)

    def learn(self, slot: RuneSlot, rune_name: str) -> None:
        """Mémorise l'icône sous ce nom, sauf si elle est déjà reconnue ainsi."""
        if self.identify(slot) == rune_name:
            return
        self.db.add_rune_template(rune_name, slot.icon, slot.icon_mask)
        self.templates.append((rune_name, slot))
