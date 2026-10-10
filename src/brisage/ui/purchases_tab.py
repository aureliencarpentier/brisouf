"""Onglet Achats : capture du chat → lignes d'achat relues → ligne de journal."""

from PIL import Image
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QGuiApplication, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from brisage.db import Database
from brisage.ocr import ocr_lines
from brisage.parsing import Purchase, merge_purchases, parse_purchases
from brisage.ui import dialogs, theme
from brisage.ui.format import SCREENSHOT_SHORTCUT, kamas, parse_int, shortcut_text
from brisage.ui.item_search import ItemSearchEdit
from brisage.ui.screen import qimage_to_pil

_COLUMNS = ["Heure", "Qté", "Ressource", "Prix (kamas)"]
_QTY, _NAME, _PRICE = 1, 2, 3
_HINT = (
    "Liste trop longue ? Fais plusieurs captures qui se chevauchent : "
    "les lignes déjà présentes sont ignorées, comme les messages qui ne sont pas des achats."
)


class PurchasesTab(QWidget):
    entry_added = Signal()

    def __init__(self, db: Database):
        super().__init__()
        self.db = db

        paste_btn = QPushButton(f"Coller une capture ({shortcut_text(QKeySequence.StandardKey.Paste)})")
        paste_btn.clicked.connect(self.paste_image)
        open_btn = QPushButton("Ouvrir des images…")
        open_btn.clicked.connect(self.open_image)
        add_row_btn = QPushButton("Ajouter une ligne")
        add_row_btn.clicked.connect(lambda: self._append_row(Purchase(1, "", 0)))
        del_row_btn = QPushButton("Supprimer la sélection")
        del_row_btn.clicked.connect(self._delete_selected_rows)
        clear_btn = QPushButton("Tout effacer")
        clear_btn.clicked.connect(self.clear)

        toolbar = QHBoxLayout()
        for btn in (paste_btn, open_btn):
            toolbar.addWidget(btn)
        toolbar.addStretch()
        for btn in (add_row_btn, del_row_btn, clear_btn):
            toolbar.addWidget(btn)

        self.table = QTableWidget(0, len(_COLUMNS))
        self.table.setHorizontalHeaderLabels(_COLUMNS)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(_NAME, QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().hide()
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.itemChanged.connect(self._refresh_totals)

        self.status = QLabel(_HINT)
        theme.set_role(self.status, "muted")

        self.total_label = QLabel()
        theme.set_role(self.total_label, "total")

        self.item_edit = ItemSearchEdit(
            f"Objet à crafter puis briser… ({shortcut_text(QKeySequence.StandardKey.Find)})"
        )
        self.crafts_spin = QSpinBox()
        self.crafts_spin.setRange(1, 10_000)
        self.crafts_spin.valueChanged.connect(self._refresh_totals)
        self.per_craft_label = QLabel()
        add_btn = QPushButton("Ajouter au journal")
        add_btn.setDefault(True)
        add_btn.clicked.connect(self.add_to_journal)

        form = QFormLayout()
        form.addRow("Objet", self.item_edit)
        form.addRow("Nombre de crafts", self.crafts_spin)
        form.addRow("Coût par craft", self.per_craft_label)

        layout = QVBoxLayout(self)
        layout.addLayout(toolbar)
        layout.addWidget(self.status)
        layout.addWidget(self.table)
        layout.addWidget(self.total_label)
        layout.addLayout(form)
        layout.addWidget(add_btn, alignment=Qt.AlignmentFlag.AlignRight)

        shortcut = QShortcut(QKeySequence.StandardKey.Paste, self, activated=self.paste_image)
        shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        QShortcut(QKeySequence.StandardKey.Find, self, activated=self.item_edit.focus_search).setContext(
            Qt.ShortcutContext.WidgetWithChildrenShortcut
        )
        self._refresh_completer()
        self._refresh_totals()

    # --- Import ----------------------------------------------------------------

    def paste_image(self) -> None:
        # Laisse le collage de texte normal fonctionner dans les champs éditables.
        focus = QApplication.focusWidget()
        if isinstance(focus, QLineEdit) or self.table.state() == QAbstractItemView.State.EditingState:
            return
        qimage = QGuiApplication.clipboard().image()
        if qimage.isNull():
            dialogs.information(
                self,
                "Presse-papier vide",
                "Aucune image dans le presse-papier.\n"
                f"Capture la zone du chat avec {SCREENSHOT_SHORTCUT}, puis colle-la ici.",
            )
            return
        self._import_image(qimage_to_pil(qimage))

    def open_image(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(self, "Captures du chat", "", "Images (*.png *.jpg *.jpeg)")
        for path in paths:
            with Image.open(path) as img:
                self._import_image(img.copy())

    def _import_image(self, image: Image.Image) -> None:
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            purchases = parse_purchases(ocr_lines(image))
        finally:
            QApplication.restoreOverrideCursor()
        if not purchases:
            dialogs.warning(self, "Aucun achat", "Aucune ligne d'achat reconnue dans cette image.")
            return
        existing = self.purchases()
        if existing is None:
            # Tableau en cours de correction : on ajoute sans chercher le chevauchement.
            added = len(purchases)
            for p in purchases:
                self._append_row(p)
        else:
            merged, added = merge_purchases(existing, purchases)
            self._set_rows(merged)
        skipped = len(purchases) - added
        message = f"Capture lue : {added} ligne(s) ajoutée(s)"
        if skipped:
            message += f", {skipped} déjà présente(s) ignorée(s)"
        self.status.setText(message + ".")

    # --- Tableau ---------------------------------------------------------------

    def _append_row(self, p: Purchase) -> None:
        self.table.blockSignals(True)
        row = self.table.rowCount()
        self.table.insertRow(row)
        values = [p.time or "", str(p.quantity), p.name, kamas(p.price)]
        for col, value in enumerate(values):
            item = QTableWidgetItem(value)
            if col != _NAME:
                item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.table.setItem(row, col, item)
        self.table.blockSignals(False)
        self._refresh_totals()

    def _set_rows(self, purchases: list[Purchase]) -> None:
        self.table.setRowCount(0)
        for p in purchases:
            self._append_row(p)

    def _delete_selected_rows(self) -> None:
        for row in sorted({i.row() for i in self.table.selectedIndexes()}, reverse=True):
            self.table.removeRow(row)
        self._refresh_totals()

    def clear(self) -> None:
        self.table.setRowCount(0)
        self.status.setText(_HINT)
        self._refresh_totals()

    def purchases(self) -> list[Purchase] | None:
        """Lignes du tableau, ou None si une quantité ou un prix est illisible."""
        result = []
        for row in range(self.table.rowCount()):
            text = lambda col: (self.table.item(row, col) or QTableWidgetItem()).text()
            qty, price = parse_int(text(_QTY)), parse_int(text(_PRICE))
            if qty is None or price is None:
                return None
            result.append(Purchase(qty, text(_NAME).strip(), price, text(0).strip() or None))
        return result

    def _refresh_totals(self) -> None:
        purchases = self.purchases()
        if purchases is None:
            self.total_label.setText("Total : quantité ou prix invalide")
            self.per_craft_label.setText("—")
            return
        total = sum(p.price for p in purchases)
        self.total_label.setText(f"Total : {kamas(total)} kamas  ({len(purchases)} lignes)")
        self.per_craft_label.setText(f"{kamas(round(total / self.crafts_spin.value()))} kamas")

    def _refresh_completer(self) -> None:
        self.item_edit.add_names(self.db.item_names())

    # --- Validation ------------------------------------------------------------

    def add_to_journal(self) -> None:
        purchases = self.purchases()
        item_name = self.item_edit.text().strip()
        if not item_name:
            dialogs.warning(self, "Objet manquant", "Indique l'objet crafté.")
            return
        if not purchases:
            dialogs.warning(self, "Aucun achat", "Ajoute au moins une ligne d'achat valide.")
            return
        self.db.add_entry(item_name, self.crafts_spin.value(), purchases)
        self.clear()
        self.item_edit.clear()
        self.crafts_spin.setValue(1)
        self._refresh_completer()
        self.entry_added.emit()
