"""Champ de recherche d'un objet du jeu, partagé par les onglets Achats et Recherche."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QStandardItem, QStandardItemModel
from PySide6.QtWidgets import QLineEdit

from brisage import theory
from brisage.ui.completion import folded_completer
from brisage.ui.format import fold

_NAME_ROLE = Qt.ItemDataRole.UserRole + 1


def find_item(name: str) -> theory.Item | None:
    """Objet du catalogue portant ce nom, sans tenir compte de la casse ni des accents."""
    catalog = theory.items()
    wanted = fold(name.strip())
    return catalog.get(name) or next((i for n, i in catalog.items() if fold(n) == wanted), None)


class ItemSearchEdit(QLineEdit):
    """Recherche par morceau de nom, sans casse ni accents, avec niveau et type dans la liste.

    `item_selected` est émis avec le nom exact de l'objet quand il est choisi
    dans la liste, ou dès qu'un nom complet est tapé ou collé.
    """

    item_selected = Signal(str)

    def __init__(self, placeholder: str):
        super().__init__()
        self.setPlaceholderText(placeholder)
        self.setClearButtonEnabled(True)
        self._model = QStandardItemModel(self)
        self._names: set[str] = set()
        for item in sorted(theory.items().values(), key=lambda i: i.name):
            self._add_row(item.name, f"{item.name}   ·   niv. {item.level}, {item.type}")
        folded_completer(self, self._model, _NAME_ROLE).activated.connect(self._choose)
        self.textEdited.connect(self._typed)

    def add_names(self, names: list[str]) -> None:
        """Propose aussi des noms hors catalogue (objets déjà saisis dans le journal)."""
        for name in names:
            if name not in self._names:
                self._add_row(name, name)

    def focus_search(self) -> None:
        self.setFocus()
        self.selectAll()

    def _add_row(self, name: str, label: str) -> None:
        row = QStandardItem(label)
        row.setData(name, _NAME_ROLE)
        self._model.appendRow(row)
        self._names.add(name)

    def _choose(self, name: str) -> None:
        if self.text() != name:
            self.setText(name)
        self.item_selected.emit(name)

    def _typed(self, text: str) -> None:
        # Un nom complet tapé ou collé suffit, sans passer par la liste.
        if (item := find_item(text)) is not None:
            self._choose(item.name)
