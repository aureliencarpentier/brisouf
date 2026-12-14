"""Onglet Prix des runes : relevé à l'HDV par capture d'écran, ou saisie manuelle."""

from PIL import Image
from PySide6.QtCore import QSettings, Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from brisage.db import Database
from brisage.runes import match_rune_name, rune_names
from brisage.ui import dialogs, sound, theme
from brisage.ui.format import fold, kamas, parse_int
from brisage.ui.watcher import BLANK_HINT, BLANK_TITLE, ZoneWatcher, looks_blank
from brisage.vision.hdv import DEFAULT_PRICE_MODE, PRICE_MODES, RuneQuote, quote_price, read_purchase_window

_COLUMNS = ["Rune", "Prix (kamas)", "Source", "Mis à jour"]
_NAME, _PRICE, _SOURCE, _DATE = range(4)
_RIGHT = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
_OK_STYLE = f"color: {theme.GREEN}; font-weight: bold;"
_ERROR_STYLE = f"color: {theme.RED}; font-weight: bold;"


class PricesTab(QWidget):
    prices_changed = Signal()

    def __init__(self, db: Database, settings: QSettings):
        super().__init__()
        self.db = db
        self.settings = settings
        self._last_updated: str | None = None
        self._last_message = ""  # pour ne pas répéter le signal d'un même relevé

        # Relevé à chaque changement du contenu de la zone (nouvelle fenêtre d'achat).
        self.watcher = ZoneWatcher(
            settings,
            "prices_zone",
            "Trace un rectangle autour de la fenêtre d'achat des runes",
            parent=self,
            interval_ms=100,
        )
        self.watcher.zone_changed.connect(self._refresh_status)
        self.watcher.new_image.connect(lambda image: self._read(image, quiet=True))
        self.watcher.blank.connect(self._capture_blocked)

        zone_btn = QPushButton("Définir la zone…")
        zone_btn.clicked.connect(self.watcher.select_zone)
        self.read_btn = QPushButton("Lire la zone")
        self.read_btn.clicked.connect(self.read_zone)
        self.watch_check = QCheckBox("Surveillance automatique")
        self.watch_check.toggled.connect(self._toggle_watch)
        self.sound_check = QCheckBox("Signal sonore")
        self.sound_check.setToolTip("Un son confirme chaque prix enregistré (ou signale un échec) : rune suivante !")
        self.sound_check.setChecked(settings.value("price_sound", True, type=bool))
        self.sound_check.toggled.connect(lambda on: settings.setValue("price_sound", on))
        self.mode_combo = QComboBox()
        for key, label in PRICE_MODES.items():
            self.mode_combo.addItem(label, key)
        self.mode_combo.setCurrentIndex(max(0, self.mode_combo.findData(self.price_mode())))
        self.mode_combo.currentIndexChanged.connect(self._mode_changed)

        zone_bar = QHBoxLayout()
        for w in (zone_btn, self.read_btn, self.watch_check, self.sound_check):
            zone_bar.addWidget(w)
        zone_bar.addStretch()
        zone_bar.addWidget(QLabel("Prix retenu"))
        zone_bar.addWidget(self.mode_combo)
        self.status = QLabel()  # zone et surveillance
        theme.set_role(self.status, "muted")
        self.last_reading = QLabel()  # résultat du dernier relevé

        self.filter_edit = QLineEdit()
        self.filter_edit.setPlaceholderText("Filtrer (ex. « Pa Vi », « Ré »)")
        self.filter_edit.textChanged.connect(self._apply_filter)

        self.table = QTableWidget(0, len(_COLUMNS))
        self.table.setHorizontalHeaderLabels(_COLUMNS)
        self.table.verticalHeader().hide()
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(_NAME, QHeaderView.ResizeMode.Stretch)
        self.table.itemChanged.connect(self._price_edited)

        layout = QVBoxLayout(self)
        layout.addLayout(zone_bar)
        layout.addWidget(self.status)
        layout.addWidget(self.last_reading)
        layout.addWidget(self.filter_edit)
        layout.addWidget(self.table)
        self.refresh()
        self._refresh_status()

    def price_mode(self) -> str:
        mode = self.settings.value("price_mode", DEFAULT_PRICE_MODE)
        return mode if mode in PRICE_MODES else DEFAULT_PRICE_MODE

    # --- Relevé à l'HDV -----------------------------------------------------------

    def read_zone(self) -> None:
        image = self.watcher.grab()
        if image is None:
            dialogs.warning(self, "Capture impossible", "Définis d'abord la zone de la fenêtre d'achat.")
        elif looks_blank(image):
            dialogs.warning(self, BLANK_TITLE, BLANK_HINT)
        else:
            self._read(image, quiet=False)

    def _toggle_watch(self, on: bool) -> None:
        if on and not self.watcher.zone:
            self.watch_check.setChecked(False)
            dialogs.warning(self, "Zone manquante", "Définis d'abord la zone de la fenêtre d'achat.")
            return
        self.watcher.start() if on else self.watcher.stop()
        self._refresh_status()

    def _capture_blocked(self) -> None:
        self.watch_check.setChecked(False)
        dialogs.warning(self, BLANK_TITLE, BLANK_HINT)

    def _read(self, image: Image.Image, quiet: bool) -> None:
        """Lit une fenêtre d'achat ; en surveillance (quiet), les erreurs vont dans la barre d'état."""
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            quote = read_purchase_window(image)
        finally:
            QApplication.restoreOverrideCursor()

        def report(message: str) -> None:
            self._signal(f"✗ {message}", ok=False)
            if not quiet:
                dialogs.information(self, "Relevé des prix", message)

        if quote is None:
            if not quiet:
                report("Aucune fenêtre d'achat reconnue dans la zone.")
            return
        name = match_rune_name(quote.name, extra=list(self.db.rune_prices()))
        if name is None:
            report(f"« {quote.name} » n'est pas une rune connue : prix ignoré.")
            return
        price = quote_price(quote, self.price_mode())
        if price is None:
            report(f"{name} : prix illisible pour le mode « {PRICE_MODES[self.price_mode()]} ».")
            return
        # Survoler la fenêtre relance une lecture : un relevé identique n'est pas répété.
        if self.db.latest_rune_quotes().get(name) != RuneQuote(name, quote.average, quote.lots):
            self.db.add_rune_quote(name, quote)
        self.db.set_rune_price(name, price, source="hdv")
        self._last_updated = name
        self._signal(f"✓ {name} : {kamas(price)} kamas enregistré — rune suivante ({self._describe_lots(quote)})", ok=True)
        self.refresh()
        self.prices_changed.emit()

    def _signal(self, message: str, ok: bool) -> None:
        """Affiche le résultat du relevé, avec un son quand il est nouveau.

        Survoler la fenêtre d'achat relance une lecture : le même relevé ne sonne qu'une fois.
        """
        self.last_reading.setText(message)
        self.last_reading.setStyleSheet(_OK_STYLE if ok else _ERROR_STYLE)
        if message != self._last_message and self.sound_check.isChecked():
            sound.play(sound.SUCCESS if ok else sound.ERROR)
        self._last_message = message

    @staticmethod
    def _describe_lots(quote: RuneQuote) -> str:
        lots = ", ".join(f"×{lot} : {kamas(price)}" for lot, price in sorted(quote.lots.items()))
        average = f"moyen : {kamas(quote.average)}" if quote.average is not None else ""
        return " · ".join(part for part in (lots, average) if part)

    def _mode_changed(self) -> None:
        """Recalcule les prix relevés à l'HDV (pas ceux saisis à la main) avec le nouveau mode."""
        mode = self.mode_combo.currentData()
        self.settings.setValue("price_mode", mode)
        sources = self.db.rune_price_sources()
        for name, quote in self.db.latest_rune_quotes().items():
            price = quote_price(quote, mode)
            if sources.get(name, "hdv") == "hdv" and price is not None:
                self.db.set_rune_price(name, price, source="hdv")
        self.refresh()
        self.prices_changed.emit()

    # --- Tableau ----------------------------------------------------------------------

    def refresh(self) -> None:
        prices = self.db.rune_prices()
        sources = self.db.rune_price_sources()
        names = sorted(set(rune_names()) | set(prices))
        self.table.blockSignals(True)
        self.table.setRowCount(len(names))
        for row, name in enumerate(names):
            price, updated_at = prices.get(name, (None, ""))
            source = {"hdv": "HDV", "manuel": "Saisi"}.get(sources.get(name, ""), "")
            values = [name, "" if price is None else kamas(price), source, updated_at.replace("T", " ")[:16]]
            for col, value in enumerate(values):
                item = QTableWidgetItem(value)
                if col != _PRICE:
                    item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                else:
                    item.setTextAlignment(_RIGHT)
                if name == self._last_updated:
                    item.setBackground(theme.GREEN_BG)
                self.table.setItem(row, col, item)
            if name == self._last_updated:
                self.table.scrollToItem(self.table.item(row, _NAME))
        self.table.blockSignals(False)
        self._apply_filter(self.filter_edit.text())

    def _apply_filter(self, text: str) -> None:
        needle = fold(text.strip())
        for row in range(self.table.rowCount()):
            self.table.setRowHidden(row, needle not in fold(self.table.item(row, _NAME).text()))

    def _price_edited(self, item: QTableWidgetItem) -> None:
        if item.column() != _PRICE:
            return
        price = parse_int(item.text())
        if price is None:
            return
        self.db.set_rune_price(self.table.item(item.row(), _NAME).text(), price)
        self.refresh()
        self.prices_changed.emit()

    def _refresh_status(self) -> None:
        self.read_btn.setEnabled(self.watcher.zone is not None)
        self.status.setText(self.watcher.describe())
