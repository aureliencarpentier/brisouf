"""Complétion par morceau de texte, sans tenir compte de la casse ni des accents.

QCompleter ne sait filtrer qu'à la casse près : « re » ne trouverait pas « Ré ».
On filtre donc nous-mêmes avec un modèle intermédiaire, et le QCompleter se
contente d'afficher la liste déjà filtrée.
"""

from PySide6.QtCore import QSortFilterProxyModel, Qt
from PySide6.QtGui import QStandardItem, QStandardItemModel
from PySide6.QtWidgets import QCompleter, QLineEdit

from brisage.ui.format import fold


class _FoldedFilter(QSortFilterProxyModel):
    def __init__(self, role: int, parent):
        super().__init__(parent)
        self.setFilterRole(role)
        self._needle = ""

    def set_needle(self, text: str) -> None:
        needle = fold(text.strip())
        if needle != self._needle:
            self.beginFilterChange()
            self._needle = needle
            self.endFilterChange(QSortFilterProxyModel.Direction.Rows)

    def filterAcceptsRow(self, row: int, parent) -> bool:
        value = self.sourceModel().index(row, 0, parent).data(self.filterRole())
        return self._needle in fold(value or "")


def folded_completer(
    edit: QLineEdit, model: QStandardItemModel, role: int = Qt.ItemDataRole.DisplayRole, max_visible: int = 12
) -> QCompleter:
    """Installe sur `edit` une complétion qui cherche le texte saisi dans `role`."""
    proxy = _FoldedFilter(role, edit)
    proxy.setSourceModel(model)
    completer = QCompleter(proxy, edit)
    completer.setCompletionRole(role)
    completer.setCompletionMode(QCompleter.CompletionMode.UnfilteredPopupCompletion)
    completer.setMaxVisibleItems(max_visible)
    edit.setCompleter(completer)

    def update(text: str) -> None:
        proxy.set_needle(text)
        if text.strip() and proxy.rowCount():
            completer.complete()
        else:
            completer.popup().hide()

    edit.textEdited.connect(update)
    return completer


def string_model(names: list[str], parent) -> QStandardItemModel:
    model = QStandardItemModel(parent)
    for name in names:
        model.appendRow(QStandardItem(name))
    return model
