"""Surveillance d'une zone de l'écran : signale chaque nouvelle image stable."""

import hashlib
import sys
from collections.abc import Callable

import numpy as np
from PIL import Image
from PySide6.QtCore import QObject, QRect, QSettings, QTimer, Signal

from brisage.ui.screen import ZoneSelector, grab_zone

if sys.platform == "darwin":
    BLANK_TITLE = "Autorisation requise"
    BLANK_HINT = (
        "La capture est vide : macOS bloque l'enregistrement de l'écran.\n\n"
        "Autorise ton terminal (ou Brisouf) dans Réglages Système → Confidentialité et sécurité → "
        "Enregistrement de l'écran, puis relance l'application."
    )
else:
    BLANK_TITLE = "Capture vide"
    BLANK_HINT = (
        "La capture est vide : la fenêtre du jeu est peut-être réduite, ou en plein écran exclusif.\n\n"
        "Affiche Dofus en mode fenêtré (ou fenêtré sans bordure), puis réessaie."
    )
_INTERVAL_MS = 1000


def looks_blank(image: Image.Image) -> bool:
    """Image unie : capture bloquée (autorisation macOS) ou fenêtre du jeu invisible."""
    low, high = image.convert("L").getextrema()
    return high - low < 8


def image_signature(image: Image.Image) -> bytes:
    """Empreinte grossière : insensible au bruit, change quand le contenu change."""
    thumb = np.asarray(image.convert("L").resize((32, 32), Image.BILINEAR)) // 16
    return hashlib.sha1(thumb.tobytes()).digest()


class ZoneWatcher(QObject):
    """Zone mémorisée (sous `settings_key`) et surveillée à intervalle régulier.

    `signature` renvoie None quand la zone ne montre rien d'intéressant ; une
    image n'est émise qu'après deux captures identiques (fenêtre en cours
    d'ouverture ou d'animation) et une seule fois tant qu'elle ne change pas.
    """

    zone_changed = Signal()
    new_image = Signal(object)  # PIL.Image
    blank = Signal()  # autorisation d'enregistrement de l'écran manquante

    def __init__(
        self,
        settings: QSettings,
        settings_key: str,
        selector_hint: str,
        signature: Callable[[Image.Image], bytes | None] = image_signature,
        parent: QObject | None = None,
        *,
        interval_ms: int = _INTERVAL_MS,
    ):
        super().__init__(parent)
        self.settings = settings
        self.settings_key = settings_key
        self.selector_hint = selector_hint
        self.signature = signature
        zone = settings.value(settings_key, None, type=QRect)
        self.zone: QRect | None = zone if zone and not zone.isEmpty() else None
        self._last: bytes | None = None
        self._pending: bytes | None = None
        self.timer = QTimer(self)
        self.timer.setInterval(interval_ms)
        self.timer.timeout.connect(self._tick)

    def select_zone(self) -> None:
        self._selector = ZoneSelector(self.selector_hint)
        self._selector.selected.connect(self._zone_selected)
        self._selector.show()
        self._selector.activateWindow()

    def _zone_selected(self, rect: QRect) -> None:
        self.zone = rect
        self.settings.setValue(self.settings_key, rect)
        self.zone_changed.emit()

    def describe(self) -> str:
        if self.zone is None:
            return "Aucune zone définie"
        z = self.zone
        active = " — surveillance active" if self.is_active() else ""
        return f"Zone : {z.width()}×{z.height()} à ({z.x()}, {z.y()}){active}"

    def grab(self) -> Image.Image | None:
        return grab_zone(self.zone) if self.zone else None

    def is_active(self) -> bool:
        return self.timer.isActive()

    def start(self) -> None:
        self._last = self._pending = None
        self.timer.start()

    def stop(self) -> None:
        self.timer.stop()

    def _tick(self) -> None:
        image = self.grab()
        if image is None:
            return
        if looks_blank(image):
            self.stop()
            self.blank.emit()
            return
        signature = self.signature(image)
        if signature is None:
            # Rien à l'écran : la prochaine apparition sera nouvelle, même identique.
            self._last = self._pending = None
            return
        if signature == self._last:
            self._pending = None
            return
        if signature != self._pending:
            self._pending = signature
            return
        self._last = signature
        self.new_image.emit(image)
