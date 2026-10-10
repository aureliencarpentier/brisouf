"""Onglet Journal : crafts enregistrés, attribution des résultats de brisage et bénéfice."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from brisage.db import Database, JournalEntry
from brisage.ui import dialogs, theme
from brisage.ui.format import kamas

_COLUMNS = ["Date", "Objet", "Crafts", "Coût", "Coût / craft", "Coefficient", "Kamas après brisage", "Bénéfice"]
_RESULT_COLUMNS = ["Date", "Objet détruit", "Objets", "Coefficient", "Valeur des runes"]
_KAMAS_COL, _PROFIT_COL = 6, 7
_RIGHT = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
_ID = Qt.ItemDataRole.UserRole


def _make_table(columns: list[str], stretch: int) -> QTableWidget:
    table = QTableWidget(0, len(columns))
    table.setHorizontalHeaderLabels(columns)
    header = table.horizontalHeader()
    header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
    header.setSectionResizeMode(stretch, QHeaderView.ResizeMode.Stretch)
    table.verticalHeader().hide()
    table.setAlternatingRowColors(True)
    table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    return table


def _fill_row(table: QTableWidget, row: int, record_id: int, values: list[str], right_from: int) -> None:
    for col, value in enumerate(values):
        item = QTableWidgetItem(value)
        item.setData(_ID, record_id)
        if col >= right_from:
            item.setTextAlignment(_RIGHT)
        table.setItem(row, col, item)


def _date(created_at: str) -> str:
    return created_at.replace("T", " ")[:16]


def _coefficient(e: JournalEntry) -> str:
    if e.coefficient is None:
        return "—"
    text = f"{round(e.coefficient)} %"
    if e.coefficient_min != e.coefficient_max:
        text += f" ({e.coefficient_min}–{e.coefficient_max})"
    return text


def _selected_id(table: QTableWidget) -> int | None:
    rows = {i.row() for i in table.selectedIndexes()}
    return table.item(min(rows), 0).data(_ID) if rows else None


class JournalTab(QWidget):
    def __init__(self, db: Database):
        super().__init__()
        self.db = db

        self.table = _make_table(_COLUMNS, stretch=1)
        delete_btn = QPushButton("Supprimer la ligne")
        delete_btn.clicked.connect(self._delete_selected)
        buttons = QHBoxLayout()
        buttons.addStretch()
        buttons.addWidget(delete_btn)
        journal = QWidget()
        journal_layout = QVBoxLayout(journal)
        journal_layout.setContentsMargins(0, 0, 0, 0)
        journal_layout.addWidget(self.table)
        journal_layout.addLayout(buttons)

        self.results_label = QLabel()
        theme.set_role(self.results_label, "heading")
        self.results_table = _make_table(_RESULT_COLUMNS, stretch=1)
        self.results_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.results_table.itemSelectionChanged.connect(self._suggest_entry)
        self.results_table.doubleClicked.connect(lambda _: self._assign_selected())
        delete_result_btn = QPushButton("Supprimer le résultat")
        delete_result_btn.clicked.connect(self._delete_result)
        assign_btn = QPushButton("Attribuer à la ligne sélectionnée du journal")
        assign_btn.clicked.connect(self._assign_selected)
        result_buttons = QHBoxLayout()
        result_buttons.addStretch()
        result_buttons.addWidget(delete_result_btn)
        result_buttons.addWidget(assign_btn)
        results = QWidget()
        results_layout = QVBoxLayout(results)
        results_layout.setContentsMargins(0, 0, 0, 0)
        results_layout.addWidget(self.results_label)
        results_layout.addWidget(self.results_table)
        results_layout.addLayout(result_buttons)

        splitter = QSplitter(Qt.Orientation.Vertical)
        splitter.addWidget(journal)
        splitter.addWidget(results)
        splitter.setSizes([400, 220])
        layout = QVBoxLayout(self)
        layout.addWidget(splitter)
        self.refresh()

    def refresh(self) -> None:
        entries = self.db.entries()
        self.table.setRowCount(len(entries))
        for row, e in enumerate(entries):
            values = [
                _date(e.created_at),
                e.item_name,
                str(e.crafts),
                kamas(e.cost),
                kamas(round(e.cost_per_craft)),
                _coefficient(e),
                "—" if e.kamas_obtained is None else kamas(e.kamas_obtained),
                "—" if e.profit is None else kamas(e.profit),
            ]
            _fill_row(self.table, row, e.id, values, right_from=2)
            if e.profit is not None:
                color = QColor(theme.GREEN if e.profit >= 0 else theme.RED)
                self.table.item(row, _PROFIT_COL).setForeground(color)

        results = self.db.results(unassigned_only=True)
        self.results_label.setText(f"Résultats de brisage à attribuer ({len(results)})")
        self.results_table.setRowCount(len(results))
        for row, r in enumerate(results):
            values = [
                _date(r.created_at),
                r.item_name or "",
                "" if r.item_count is None else str(r.item_count),
                "" if r.coefficient is None else f"{r.coefficient} %",
                kamas(r.value),
            ]
            _fill_row(self.results_table, row, r.id, values, right_from=2)

    def _suggest_entry(self) -> None:
        """Présélectionne la ligne la plus récente du même objet, sans kamas de préférence."""
        row = self.results_table.currentRow()
        if row < 0:
            return
        name = self.results_table.item(row, 1).text().strip().lower()
        same_item = [r for r in range(self.table.rowCount()) if self.table.item(r, 1).text().strip().lower() == name]
        still_open = [r for r in same_item if self.table.item(r, _KAMAS_COL).text() == "—"]
        if same_item:
            self.table.selectRow((still_open or same_item)[0])

    def _assign_selected(self) -> None:
        result_id = _selected_id(self.results_table)
        entry_id = _selected_id(self.table)
        if result_id is None or entry_id is None:
            dialogs.information(self, "Attribution", "Sélectionne un résultat et une ligne du journal.")
            return
        self.db.assign_result(result_id, entry_id)
        self.refresh()

    def _delete_result(self) -> None:
        result_id = _selected_id(self.results_table)
        if result_id is not None and dialogs.confirm(self, "Supprimer", "Supprimer ce résultat de brisage ?"):
            self.db.delete_result(result_id)
            self.refresh()

    def _delete_selected(self) -> None:
        rows = {i.row() for i in self.table.selectedIndexes()}
        if not rows:
            return
        if not dialogs.confirm(self, "Supprimer", f"Supprimer {len(rows)} ligne(s) du journal ?"):
            return
        for row in rows:
            self.db.delete_entry(self.table.item(row, 0).data(_ID))
        self.refresh()
