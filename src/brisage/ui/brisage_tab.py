"""Onglet Brisage : capture de la fenêtre de résultat → runes relues → résultat enregistré."""

import numpy as np
from PIL import Image
from PySide6.QtCore import QSettings, Qt, Signal
from PySide6.QtGui import QColor, QGuiApplication, QImage, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QCompleter,
    QFileDialog,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLayout,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from brisage.db import Database, RuneLine
from brisage.runes import rune_names
from brisage.ui import dialogs
from brisage.ui.format import kamas, parse_int, shortcut_text
from brisage.ui.screen import qimage_to_pil
from brisage.ui.watcher import BLANK_HINT, BLANK_TITLE, ZoneWatcher, looks_blank
from brisage.vision.concassage import ConcassageRow, RuneSlot, analyze, result_signature
from brisage.vision.library import MATCH_MAX_PIXELS, RuneLibrary, icon_distance

_COLUMNS = ["", "Rune", "Qté", "Prix unitaire", "Total"]
_ICON, _RUNE, _QTY, _PRICE, _TOTAL = range(5)
_RIGHT = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
_INVALID = QColor(214, 69, 69, 90)
def _icon_pixmap(icon: np.ndarray, size: int = 40) -> QPixmap:
    h, w, _ = icon.shape
    data = np.ascontiguousarray(icon)
    image = QImage(data.data, w, h, 3 * w, QImage.Format.Format_RGB888).copy()
    return QPixmap.fromImage(image).scaled(size, size, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)


class RowEditor(QGroupBox):
    """Relecture d'une ligne du résultat (un objet détruit et ses runes)."""

    changed = Signal()
    dismissed = Signal()
    rune_named = Signal(object, str)  # case, nom choisi
    price_entered = Signal(str, int)  # rune, prix saisi

    def __init__(self, row: ConcassageRow, prices: dict[str, int]):
        super().__init__()
        self.row = row
        self.prices = prices

        self.item_edit = QLineEdit(row.item_name or "")
        self.item_edit.setPlaceholderText("Objet détruit")
        self.coef_spin = QSpinBox()
        self.coef_spin.setRange(0, 1000)
        self.coef_spin.setSuffix(" %")
        self.coef_spin.setSpecialValueText("non lu")  # 0 : coefficient inconnu
        self.coef_spin.setValue(row.coefficient or 0)
        self.count_spin = QSpinBox()
        self.count_spin.setRange(1, 10_000)
        self.count_spin.setPrefix("× ")
        self.count_spin.setValue(row.item_count or 1)
        dismiss_btn = QPushButton("Ignorer")
        dismiss_btn.clicked.connect(self.dismissed)

        header = QHBoxLayout()
        header.addWidget(self.item_edit, 1)
        header.addWidget(QLabel("Coefficient"))
        header.addWidget(self.coef_spin)
        header.addWidget(QLabel("Objets"))
        header.addWidget(self.count_spin)
        header.addWidget(dismiss_btn)

        self.table = QTableWidget(len(row.slots), len(_COLUMNS))
        self.table.setHorizontalHeaderLabels(_COLUMNS)
        self.table.verticalHeader().hide()
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        header_view = self.table.horizontalHeader()
        header_view.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header_view.setSectionResizeMode(_RUNE, QHeaderView.ResizeMode.Stretch)

        self.table.blockSignals(True)
        for i, slot in enumerate(row.slots):
            self.table.setRowHeight(i, 46)
            icon = QLabel()
            icon.setPixmap(_icon_pixmap(slot.icon))
            icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.table.setCellWidget(i, _ICON, icon)

            combo = QComboBox()
            combo.setEditable(True)
            combo.addItems([""] + rune_names())
            completer = QCompleter(rune_names(), combo)
            completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
            completer.setFilterMode(Qt.MatchFlag.MatchContains)
            combo.setCompleter(completer)
            combo.setCurrentText(slot.rune_name or "")
            combo.currentTextChanged.connect(lambda name, i=i: self._rune_changed(i, name))
            self.table.setCellWidget(i, _RUNE, combo)

            price = prices.get(slot.rune_name or "")
            for col, value in (
                (_QTY, "" if slot.quantity is None else str(slot.quantity)),
                (_PRICE, "" if price is None else kamas(price)),
                (_TOTAL, ""),
            ):
                item = QTableWidgetItem(value)
                item.setTextAlignment(_RIGHT)
                if col == _TOTAL:
                    item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                self.table.setItem(i, col, item)
        self.table.blockSignals(False)
        self.table.itemChanged.connect(self._item_changed)
        self.table.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        height = self.table.horizontalHeader().sizeHint().height() + sum(self.table.rowHeight(i) for i in range(len(row.slots)))
        self.table.setFixedHeight(height + 2 * self.table.frameWidth())
        # Chaque résultat garde sa hauteur : c'est la zone de défilement qui s'allonge.
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)

        self.summary = QLabel()
        layout = QVBoxLayout(self)
        layout.addLayout(header)
        if row.low_resolution:
            warning = QLabel("⚠ Capture en basse résolution : vérifie les quantités, ou agrandis la fenêtre du jeu.")
            warning.setStyleSheet("color: #e0a030;")
            layout.addWidget(warning)
        layout.addWidget(self.table)
        layout.addWidget(self.summary, alignment=Qt.AlignmentFlag.AlignRight)
        self._refresh()

    def _rune_changed(self, row: int, name: str) -> None:
        price = self.prices.get(name.strip())
        if price is not None:
            self.table.item(row, _PRICE).setText(kamas(price))
        self._refresh()
        if name.strip():
            self.rune_named.emit(self.row.slots[row], name.strip())

    def _item_changed(self, item: QTableWidgetItem) -> None:
        self._refresh()
        name = self.table.cellWidget(item.row(), _RUNE).currentText().strip()
        price = parse_int(item.text())
        if item.column() == _PRICE and name and price is not None:
            self.price_entered.emit(name, price)

    def fill_rune(self, source: RuneSlot, name: str) -> None:
        """Nomme les runes encore sans nom dont l'icône est celle de `source`."""
        for i, slot in enumerate(self.row.slots):
            combo = self.table.cellWidget(i, _RUNE)
            if slot is not source and not combo.currentText().strip() and icon_distance(slot, source) <= MATCH_MAX_PIXELS:
                combo.setCurrentText(name)

    def fill_price(self, name: str, price: int) -> None:
        """Reporte le prix sur les runes de ce nom encore sans prix."""
        for i, (_slot, line_name, _qty, line_price) in enumerate(self.lines()):
            if line_name == name and line_price is None:
                self.table.item(i, _PRICE).setText(kamas(price))

    def lines(self) -> list[tuple[RuneSlot, str, int | None, int | None]]:
        """(case, nom de rune, quantité, prix unitaire) pour chaque rune."""
        return [
            (
                slot,
                self.table.cellWidget(i, _RUNE).currentText().strip(),
                parse_int(self.table.item(i, _QTY).text()),
                parse_int(self.table.item(i, _PRICE).text()),
            )
            for i, slot in enumerate(self.row.slots)
        ]

    def missing(self) -> list[str]:
        problems = []
        if not self.item_edit.text().strip():
            problems.append("objet")
        lines = self.lines()
        if any(not name for _, name, _, _ in lines):
            problems.append("nom de rune")
        if any(qty is None for _, _, qty, _ in lines):
            problems.append("quantité")
        if any(price is None for _, _, _, price in lines):
            problems.append("prix")
        return problems

    def value(self) -> int:
        return sum(qty * price for _, _, qty, price in self.lines() if qty is not None and price is not None)

    def _refresh(self) -> None:
        self.table.blockSignals(True)
        for i, (_slot, name, qty, price) in enumerate(self.lines()):
            total = self.table.item(i, _TOTAL)
            total.setText(kamas(qty * price) if qty is not None and price is not None else "")
            if price is not None:
                self.table.item(i, _PRICE).setText(kamas(price))
            for col, ok in ((_QTY, qty is not None), (_PRICE, price is not None)):
                self.table.item(i, col).setBackground(QColor(0, 0, 0, 0) if ok else _INVALID)
            combo = self.table.cellWidget(i, _RUNE)
            combo.setStyleSheet("" if name else "QComboBox { background: rgba(214, 69, 69, 90); }")
        self.table.blockSignals(False)
        missing = self.missing()
        suffix = f"  —  à compléter : {', '.join(missing)}" if missing else ""
        self.summary.setText(f"Valeur : {kamas(self.value())} kamas{suffix}")
        self.changed.emit()


class BrisageTab(QWidget):
    result_saved = Signal()

    def __init__(self, db: Database, library: RuneLibrary, settings: QSettings):
        super().__init__()
        self.db = db
        self.library = library
        self.settings = settings
        self.editors: list[RowEditor] = []
        # Une analyse par ouverture de la fenêtre de résultat.
        self.watcher = ZoneWatcher(
            settings, "zone", "Trace un rectangle autour de la fenêtre « Résultat du concassage »",
            signature=result_signature, parent=self,
        )
        self.watcher.zone_changed.connect(self._refresh)
        self.watcher.new_image.connect(self._analyze)
        self.watcher.blank.connect(self._capture_blocked)

        zone_btn = QPushButton("Définir la zone…")
        zone_btn.clicked.connect(self.watcher.select_zone)
        self.analyze_btn = QPushButton("Analyser la zone")
        self.analyze_btn.clicked.connect(self.analyze_zone)
        self.watch_check = QCheckBox("Surveillance automatique")
        self.watch_check.toggled.connect(self._toggle_watch)
        self.auto_save_check = QCheckBox("Enregistrer automatiquement si tout est reconnu")
        self.auto_save_check.setChecked(self.settings.value("auto_save", False, type=bool))
        self.auto_save_check.toggled.connect(lambda on: self.settings.setValue("auto_save", on))
        paste_btn = QPushButton(f"Coller une capture ({shortcut_text(QKeySequence.StandardKey.Paste)})")
        paste_btn.clicked.connect(self.paste_image)
        open_btn = QPushButton("Ouvrir une image…")
        open_btn.clicked.connect(self.open_image)

        zone_bar = QHBoxLayout()
        for w in (zone_btn, self.analyze_btn, self.watch_check, self.auto_save_check):
            zone_bar.addWidget(w)
        zone_bar.addStretch()
        image_bar = QHBoxLayout()
        image_bar.addWidget(paste_btn)
        image_bar.addWidget(open_btn)
        image_bar.addStretch()
        self.status = QLabel()
        self.status.setStyleSheet("color: gray;")

        self.editors_layout = QVBoxLayout()
        # Sans cela, la zone de défilement écrase les résultats au lieu de défiler.
        self.editors_layout.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
        self.editors_layout.addStretch()
        container = QWidget()
        container.setLayout(self.editors_layout)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(container)

        self.total_label = QLabel()
        self.total_label.setStyleSheet("font-size: 16px; font-weight: bold;")
        clear_btn = QPushButton("Tout ignorer")
        clear_btn.clicked.connect(self.clear)
        self.save_btn = QPushButton("Enregistrer")
        self.save_btn.setDefault(True)
        self.save_btn.clicked.connect(self.save)
        bottom = QHBoxLayout()
        bottom.addWidget(self.total_label)
        bottom.addStretch()
        bottom.addWidget(clear_btn)
        bottom.addWidget(self.save_btn)

        layout = QVBoxLayout(self)
        layout.addLayout(zone_bar)
        layout.addLayout(image_bar)
        layout.addWidget(self.status)
        layout.addWidget(scroll, 1)
        layout.addLayout(bottom)

        shortcut = QShortcut(QKeySequence.StandardKey.Paste, self, activated=self.paste_image)
        shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self._refresh()

    # --- Zone et surveillance ----------------------------------------------------

    def analyze_zone(self) -> None:
        image = self.watcher.grab()
        if image is None:
            dialogs.warning(self, "Capture impossible", "Définis d'abord la zone à surveiller.")
            return
        if looks_blank(image):
            dialogs.warning(self, BLANK_TITLE, BLANK_HINT)
            return
        if not self._analyze(image):
            dialogs.information(
                self,
                "Aucun résultat",
                "Aucune fenêtre « Résultat du concassage » dans la zone.\n"
                "Vérifie que la zone couvre bien la fenêtre de résultat.",
            )

    def _toggle_watch(self, on: bool) -> None:
        if on and not self.watcher.zone:
            self.watch_check.setChecked(False)
            dialogs.warning(self, "Zone manquante", "Définis d'abord la zone à surveiller.")
            return
        self.watcher.start() if on else self.watcher.stop()
        self._refresh()

    def _capture_blocked(self) -> None:
        self.watch_check.setChecked(False)
        dialogs.warning(self, BLANK_TITLE, BLANK_HINT)

    # --- Import d'images ---------------------------------------------------------

    def paste_image(self) -> None:
        if isinstance(QApplication.focusWidget(), (QLineEdit, QComboBox)):
            return
        qimage = QGuiApplication.clipboard().image()
        if qimage.isNull():
            dialogs.information(self, "Presse-papier vide", "Aucune image dans le presse-papier.")
            return
        if not self._analyze(qimage_to_pil(qimage)):
            dialogs.information(self, "Aucun résultat", "Aucune fenêtre « Résultat du concassage » dans l'image.")

    def open_image(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Capture du concassage", "", "Images (*.png *.jpg *.jpeg)")
        if not path:
            return
        with Image.open(path) as img:
            if not self._analyze(img.convert("RGB")):
                dialogs.information(self, "Aucun résultat", "Aucune fenêtre « Résultat du concassage » dans l'image.")

    def _analyze(self, image: Image.Image) -> bool:
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            rows = analyze(image)
            self.library.identify_rows(rows)
        finally:
            QApplication.restoreOverrideCursor()
        if not rows:
            return False
        prices = {name: price for name, (price, _) in self.db.rune_prices().items()}
        for row in rows:
            self._add_editor(RowEditor(row, prices))
        if self.auto_save_check.isChecked() and not any(e.missing() for e in self.editors):
            self.save()
        return True

    # --- Relecture et enregistrement ------------------------------------------------

    def _add_editor(self, editor: RowEditor) -> None:
        editor.changed.connect(self._refresh)
        # Un même objet brisé plusieurs fois donne plusieurs lignes aux mêmes runes :
        # une rune nommée ou un prix saisi une fois vaut pour toutes.
        editor.rune_named.connect(lambda slot, name: [e.fill_rune(slot, name) for e in self.editors])
        editor.price_entered.connect(lambda name, price: [e.fill_price(name, price) for e in self.editors])
        editor.dismissed.connect(lambda: self._remove_editor(editor))
        self.editors.append(editor)
        self.editors_layout.insertWidget(self.editors_layout.count() - 1, editor)
        self._refresh()

    def _remove_editor(self, editor: RowEditor) -> None:
        self.editors.remove(editor)
        self.editors_layout.removeWidget(editor)
        editor.hide()
        editor.deleteLater()
        self._refresh()

    def clear(self) -> None:
        for editor in list(self.editors):
            self._remove_editor(editor)

    def save(self) -> None:
        incomplete = [e for e in self.editors if e.missing()]
        if incomplete:
            names = ", ".join(e.item_edit.text().strip() or "objet sans nom" for e in incomplete)
            dialogs.warning(self, "Résultat incomplet", f"Complète d'abord : {names}.")
            return
        known_prices = {name: price for name, (price, _) in self.db.rune_prices().items()}
        for editor in self.editors:
            runes = []
            for slot, name, qty, price in editor.lines():
                self.library.learn(slot, name)
                if known_prices.get(name) != price:
                    self.db.set_rune_price(name, price)
                    known_prices[name] = price
                runes.append(RuneLine(name, qty, price))
            self.db.add_result(
                runes,
                item_name=editor.item_edit.text().strip(),
                coefficient=editor.coef_spin.value() or None,
                item_count=editor.count_spin.value(),
            )
        saved = len(self.editors)
        self.clear()
        if saved:
            self.status.setText(f"{saved} résultat(s) enregistré(s) — à attribuer dans le Journal.")
            self.result_saved.emit()

    def _refresh(self) -> None:
        total = sum(e.value() for e in self.editors)
        self.total_label.setText(f"Total : {kamas(total)} kamas" if self.editors else "")
        self.save_btn.setEnabled(bool(self.editors))
        self.analyze_btn.setEnabled(self.watcher.zone is not None)
        if not self.status.text() or self.status.text().startswith(("Zone", "Aucune zone")):
            self.status.setText(self.watcher.describe())
