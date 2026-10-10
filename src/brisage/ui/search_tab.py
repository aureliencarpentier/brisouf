"""Onglet Recherche : rentabilité théorique du brisage d'un objet, avec ou sans focus."""

import math
from difflib import get_close_matches

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QFont, QKeySequence, QShortcut, QStandardItem, QStandardItemModel
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QCompleter,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QSplitter,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from brisage import theory
from brisage.db import Database
from brisage.ui.format import kamas, parse_int, parse_kamas, shortcut_text

_STRATEGY_COLUMNS = ["Brisage", "Runes obtenues", "Kamas", "Bénéfice", "Rentable dès", "Écart / sans focus"]
_LINE_COLUMNS = ["Effet", "Jet", "Rune", "Runes", "Prix unitaire", "Valeur"]
_LINE_PRICE = 4
_COEFFICIENTS = [*range(10, 201, 10), 250, 300, 400, 500]
_NO_FOCUS = "Sans focus"
_NAME_ROLE = Qt.ItemDataRole.UserRole + 1
_RIGHT = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
_GREEN, _RED = QColor("#2e9d4f"), QColor("#d64545")
# Fonds translucides : lisibles en thème clair comme en thème sombre.
_BEST_BG, _CURRENT_BG, _MISSING_BG = QColor(46, 157, 79, 45), QColor(60, 120, 220, 45), QColor(214, 69, 69, 50)
_FOCUS_TIP = "Focus : tout l'objet est converti en {rune}. Cette ligne compte en entier, les autres pour moitié."


def _table(columns: list[str], stretch: int | None) -> QTableWidget:
    table = QTableWidget(0, len(columns))
    table.setHorizontalHeaderLabels(columns)
    header = table.horizontalHeader()
    header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
    if stretch is None:
        header.setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
    else:
        header.setSectionResizeMode(stretch, QHeaderView.ResizeMode.Stretch)
    table.verticalHeader().hide()
    table.setAlternatingRowColors(True)
    table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    return table


def _cell(
    text: str, right: bool = False, color: QColor | None = None, bold: bool = False, tip: str = ""
) -> QTableWidgetItem:
    item = QTableWidgetItem(text)
    item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
    if right:
        item.setTextAlignment(_RIGHT)
    if color is not None:
        item.setForeground(color)
    if bold:
        font = QFont()
        font.setBold(True)
        item.setFont(font)
    if tip:
        item.setToolTip(tip)
    return item


def _paint_row(table: QTableWidget, row: int, color: QColor) -> None:
    for col in range(table.columnCount()):
        table.item(row, col).setBackground(color)


def _count(value: float) -> str:
    return f"{value:.1f}".replace(".", ",")


def _signed(value: float) -> str:
    return ("+" if value > 0 else "") + kamas(round(value))


def _short(rune: str) -> str:
    """« Rune Ré Per Terre » → « Ré Per Terre », pour des colonnes lisibles."""
    return rune.removeprefix("Rune ")


def _strategy_label(focus: str | None) -> str:
    return _NO_FOCUS if focus is None else f"Focus {_short(focus)}"


def _profit_color(profit: float) -> QColor:
    return _GREEN if profit >= 0 else _RED


class KamasEdit(QLineEdit):
    """Montant en kamas : accepte « 30000 », « 30 000 », « 30k » ou « 1,5M »."""

    valueChanged = Signal(int)

    def __init__(self):
        super().__init__()
        self.setPlaceholderText("ex. 30k")
        self.setAlignment(_RIGHT)
        self.setToolTip("Prix d'achat des ressources pour un craft. Raccourcis : 30k = 30 000, 1,5M = 1 500 000.")
        self._value = 0
        self.textEdited.connect(self._parse)
        self.editingFinished.connect(lambda: self.setText(kamas(self._value) if self._value else ""))

    def value(self) -> int:
        return self._value

    def setValue(self, value: int) -> None:
        self.setText(kamas(value) if value else "")
        self._set(value)

    def _parse(self, text: str) -> None:
        value = parse_kamas(text)
        self.setStyleSheet("" if value is not None or not text.strip() else "color: #d64545;")
        if value is not None or not text.strip():
            self._set(value or 0)

    def _set(self, value: int) -> None:
        if value != self._value:
            self._value = value
            self.valueChanged.emit(value)


class _Tile(QFrame):
    """Chiffre clé : légende, valeur, précision."""

    def __init__(self, caption: str):
        super().__init__()
        self.setObjectName("tile")
        self.setStyleSheet("#tile { border: 1px solid palette(mid); border-radius: 8px; }")
        title = QLabel(caption.upper())
        title.setStyleSheet("color: gray; font-size: 11px; font-weight: bold;")
        self.value = QLabel()
        self.value.setStyleSheet("font-size: 20px; font-weight: bold;")
        self.detail = QLabel()
        self.detail.setStyleSheet("color: gray;")
        self.detail.setWordWrap(True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 8, 12, 10)
        layout.setSpacing(2)
        for w in (title, self.value, self.detail):
            layout.addWidget(w)

    def set(self, value: str, detail: str = "", color: QColor | None = None) -> None:
        self.value.setText(value)
        self.value.setStyleSheet(
            "font-size: 20px; font-weight: bold;" + (f" color: {color.name()};" if color else "")
        )
        self.detail.setText(detail)


class SearchTab(QWidget):
    prices_changed = Signal()

    def __init__(self, db: Database):
        super().__init__()
        self.db = db
        self.item: theory.Item | None = None

        # --- Barre de saisie ---------------------------------------------------
        self.item_edit = QLineEdit()
        self.item_edit.setPlaceholderText(f"Rechercher un objet… ({shortcut_text(QKeySequence.StandardKey.Find)})")
        self.item_edit.setClearButtonEnabled(True)
        model = QStandardItemModel(self)
        for item in sorted(theory.items().values(), key=lambda i: i.name):
            row = QStandardItem(f"{item.name}   ·   niv. {item.level}, {item.type}")
            row.setData(item.name, _NAME_ROLE)
            model.appendRow(row)
        completer = QCompleter(model, self)
        completer.setCompletionRole(_NAME_ROLE)
        completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        completer.setFilterMode(Qt.MatchFlag.MatchContains)
        completer.setMaxVisibleItems(12)
        completer.activated.connect(self.select_item)
        self.item_edit.setCompleter(completer)
        self.item_edit.returnPressed.connect(lambda: self.select_item(self.item_edit.text()))
        self.item_edit.textEdited.connect(self._typed)
        QShortcut(QKeySequence.StandardKey.Find, self, activated=self._focus_search).setContext(
            Qt.ShortcutContext.WidgetWithChildrenShortcut
        )

        self.cost_edit = KamasEdit()
        self.cost_edit.valueChanged.connect(self.refresh)
        self.coef_spin = QSpinBox()
        self.coef_spin.setRange(1, 4000)
        self.coef_spin.setValue(100)
        self.coef_spin.setSuffix(" %")
        self.coef_spin.setToolTip("Coefficient de brisage de l'objet, affiché par le jeu dans l'atelier.")
        self.coef_spin.valueChanged.connect(self.refresh)
        self.roll_combo = QComboBox()
        for key, label in theory.ROLLS.items():
            self.roll_combo.addItem(label, key)
        self.roll_combo.setToolTip("Valeur des effets de l'objet crafté : moyenne, meilleur ou pire jet possible.")
        self.roll_combo.currentIndexChanged.connect(self.refresh)

        inputs = QGridLayout()
        inputs.setHorizontalSpacing(12)
        inputs.setVerticalSpacing(2)
        for col, (caption, widget, stretch) in enumerate(
            [
                ("Objet", self.item_edit, 4),
                ("Prix d'achat par craft (kamas)", self.cost_edit, 2),
                ("Coefficient", self.coef_spin, 1),
                ("Jet", self.roll_combo, 1),
            ]
        ):
            label = QLabel(caption)
            label.setStyleSheet("color: gray; font-size: 11px;")
            inputs.addWidget(label, 0, col)
            inputs.addWidget(widget, 1, col)
            inputs.setColumnStretch(col, stretch)
        self.prefill_label = QLabel()
        self.prefill_label.setStyleSheet("color: gray; font-size: 11px;")
        self.prefill_label.hide()

        # --- Page vide ou objet inconnu --------------------------------------
        self.empty_title = QLabel()
        self.empty_title.setStyleSheet("font-size: 16px; font-weight: bold;")
        self.empty_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_hint = QLabel()
        self.empty_hint.setStyleSheet("color: gray;")
        self.empty_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_hint.setWordWrap(True)
        self.suggestions = QHBoxLayout()
        empty = QWidget()
        empty_layout = QVBoxLayout(empty)
        empty_layout.addStretch()
        empty_layout.addWidget(self.empty_title)
        empty_layout.addWidget(self.empty_hint)
        empty_layout.addLayout(self.suggestions)
        empty_layout.addStretch(2)

        # --- Résultats ---------------------------------------------------------
        self.item_title = QLabel()
        self.item_title.setStyleSheet("font-size: 18px; font-weight: bold;")
        self.item_subtitle = QLabel()
        self.item_subtitle.setStyleSheet("color: gray;")
        title_row = QHBoxLayout()
        title_row.addWidget(self.item_title)
        title_row.addWidget(self.item_subtitle, 1, Qt.AlignmentFlag.AlignBottom)

        self.tiles = {
            "best": _Tile("Meilleur choix"),
            "value": _Tile("Kamas attendus"),
            "profit": _Tile("Bénéfice"),
            "threshold": _Tile("Rentable dès"),
        }
        tiles = QHBoxLayout()
        for tile in self.tiles.values():
            tiles.addWidget(tile, 1)

        self.missing_label = QLabel()
        self.missing_label.setWordWrap(True)
        self.missing_label.setStyleSheet(
            "background: rgba(214, 69, 69, 40); border-radius: 6px; padding: 6px 10px;"
        )

        self.strategies_table = _table(_STRATEGY_COLUMNS, stretch=1)
        self.lines_table = _table(_LINE_COLUMNS, stretch=0)
        self.lines_table.setEditTriggers(
            QAbstractItemView.EditTrigger.SelectedClicked
            | QAbstractItemView.EditTrigger.DoubleClicked
            | QAbstractItemView.EditTrigger.EditKeyPressed
            | QAbstractItemView.EditTrigger.AnyKeyPressed
        )
        self.lines_table.itemChanged.connect(self._price_edited)
        self.profit_table = _table(["Coefficient", _NO_FOCUS, "Meilleur focus"], stretch=None)

        left = QSplitter(Qt.Orientation.Vertical)
        left.addWidget(self._titled(
            "Focus ou sans focus ?", "au coefficient et au jet choisis — survole un focus pour le détail",
            self.strategies_table,
        ))
        left.addWidget(self._titled(
            "Effets de l'objet", "clique sur un prix pour le modifier", self.lines_table,
        ))
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.addWidget(left)
        splitter.addWidget(self._titled(
            "Bénéfice selon le coefficient", "ligne bleue : coefficient actuel", self.profit_table,
        ))
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 2)

        results = QWidget()
        results_layout = QVBoxLayout(results)
        results_layout.setContentsMargins(0, 0, 0, 0)
        results_layout.addLayout(title_row)
        results_layout.addLayout(tiles)
        results_layout.addWidget(self.missing_label)
        results_layout.addWidget(splitter, 1)

        self.pages = QStackedWidget()
        self.pages.addWidget(empty)
        self.pages.addWidget(results)

        layout = QVBoxLayout(self)
        layout.addLayout(inputs)
        layout.addWidget(self.prefill_label)
        layout.addWidget(self.pages, 1)
        self.refresh()

    @staticmethod
    def _titled(title: str, hint: str, table: QTableWidget) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(0, 6, 0, 0)
        label = QLabel(f"<b>{title}</b> <span style='color: gray;'>— {hint}</span>")
        layout.addWidget(label)
        layout.addWidget(table)
        return widget

    def _focus_search(self) -> None:
        self.item_edit.setFocus()
        self.item_edit.selectAll()

    # --- Sélection -------------------------------------------------------------

    def _find(self, name: str) -> theory.Item | None:
        catalog = theory.items()
        wanted = name.strip().casefold()
        return catalog.get(name) or next((i for n, i in catalog.items() if n.casefold() == wanted), None)

    def _typed(self, text: str) -> None:
        # Un nom complet tapé ou collé suffit, sans passer par la liste.
        if (item := self._find(text)) is not None and item is not self.item:
            self.select_item(item.name)

    def select_item(self, name: str) -> None:
        item = self._find(name)
        self.item = item
        self.prefill_label.clear()
        self.prefill_label.hide()
        if item is not None:
            if self.item_edit.text() != item.name:
                self.item_edit.setText(item.name)
            # Pré-remplissage à partir de l'historique : dernier coût par craft et dernier coefficient.
            notes = []
            cost, coefficient = self.db.last_cost_per_craft(item.name), self.db.last_coefficient(item.name)
            if cost:
                self.cost_edit.blockSignals(True)
                self.cost_edit.setValue(round(cost))
                self.cost_edit.blockSignals(False)
                notes.append(f"prix d'achat de ton dernier craft ({kamas(round(cost))} kamas)")
            if coefficient:
                self.coef_spin.blockSignals(True)
                self.coef_spin.setValue(coefficient)
                self.coef_spin.blockSignals(False)
                notes.append(f"coefficient de ton dernier brisage ({coefficient} %)")
            if notes:
                self.prefill_label.setText("Pré-rempli avec le " + " et le ".join(notes) + ".")
                self.prefill_label.show()
        self.refresh()

    # --- Calcul ----------------------------------------------------------------

    def refresh(self) -> None:
        item = self.item
        if item is None:
            self._show_empty()
            return
        self.pages.setCurrentIndex(1)

        prices = {name: price for name, (price, _) in self.db.rune_prices().items()}
        cost, coefficient = self.cost_edit.value(), self.coef_spin.value()
        roll = self.roll_combo.currentData()
        # La valeur est proportionnelle au coefficient : on calcule tout à 100 %.
        values = {
            focus: theory.runes_value(item.runes(100, focus, roll), prices) for focus in [None, *item.focus_options()]
        }
        ranking = sorted(values, key=lambda f: -values[f])
        best_focus = next((f for f in ranking if f is not None), None)

        self.item_title.setText(item.name)
        self.item_subtitle.setText(f"niveau {item.level} · {item.type} · {len(item.lines)} effets")
        self._fill_tiles(ranking, values, cost, coefficient, roll)
        missing = sorted({line.rune for line in item.lines} - set(prices))
        self.missing_label.setVisible(bool(missing))
        self.missing_label.setText(
            f"<b>Prix manquant</b> ({', '.join(missing)}) : compté 0, les résultats sont sous-estimés. "
            "Saisis-le dans <i>Effets de l'objet</i> ou relève-le dans l'onglet <i>Prix des runes</i>."
        )
        self._fill_strategies(item, ranking, values, cost, coefficient, roll)
        self._fill_lines(item, prices, coefficient, roll)
        self._fill_profits(values, best_focus, cost, coefficient)

    def _show_empty(self) -> None:
        self.pages.setCurrentIndex(0)
        while self.suggestions.count():
            widget = self.suggestions.takeAt(0).widget()
            if widget:
                widget.hide()
                widget.deleteLater()
        text = self.item_edit.text().strip()
        catalog = theory.items()
        if text:
            self.empty_title.setText(f"Aucun objet nommé « {text} »")
            names = get_close_matches(text, list(catalog), n=5, cutoff=0.5) or [
                n for n in catalog if text.casefold() in n.casefold()
            ][:5]
            self.empty_hint.setText("Vouliez-vous dire :" if names else "Vérifie l'orthographe du nom.")
        else:
            self.empty_title.setText("Quel objet veux-tu briser ?")
            self.empty_hint.setText(
                "Tape son nom ci-dessus pour estimer les kamas des runes, le meilleur focus et le "
                f"coefficient à partir duquel il est rentable.\n{len(catalog)} objets, données du jeu "
                f"{theory.game_version() or 'inconnues'}."
            )
            names = [n for n in self.db.item_names() if n in catalog][:6]
            if names:
                self.empty_hint.setText(self.empty_hint.text() + "\n\nObjets de ton journal :")
        self.suggestions.addStretch()
        for name in names:
            button = QPushButton(name)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(lambda _=False, n=name: self.select_item(n))
            self.suggestions.addWidget(button)
        self.suggestions.addStretch()

    def _fill_tiles(self, ranking, values, cost, coefficient, roll) -> None:
        best = ranking[0]
        value = values[best] * coefficient / 100
        gap = (values[best] - values[ranking[1]]) * coefficient / 100 if len(ranking) > 1 else 0
        self.tiles["best"].set(
            _strategy_label(best), f"{_signed(gap)} kamas devant « {_strategy_label(ranking[1])} »" if gap else ""
        )
        self.tiles["value"].set(kamas(round(value)), f"à {coefficient} %, {theory.ROLLS[roll].lower()}")
        threshold = theory.break_even_coefficient(cost, values[best])
        if not cost:
            self.tiles["profit"].set("—", "indique le prix d'achat")
            self.tiles["threshold"].set("—", "indique le prix d'achat")
            return
        self.tiles["profit"].set(_signed(value - cost), f"pour {kamas(cost)} kamas d'achat", _profit_color(value - cost))
        if threshold is None:
            self.tiles["threshold"].set("jamais", "aucune rune n'a de prix", _RED)
        else:
            margin = coefficient - threshold
            self.tiles["threshold"].set(
                f"{threshold:.0f} %",
                f"tu es {'au-dessus' if margin >= 0 else 'en dessous'} ({coefficient} %)",
                _profit_color(margin),
            )

    def _fill_strategies(self, item, ranking, values, cost, coefficient, roll) -> None:
        table = self.strategies_table
        table.setRowCount(len(ranking))
        for row, focus in enumerate(ranking):
            runes = item.runes(coefficient, focus, roll)
            value = values[focus] * coefficient / 100
            threshold = theory.break_even_coefficient(cost, values[focus])
            gap = (values[focus] - values[None]) * coefficient / 100
            tip = (
                "Sans focus : chaque ligne donne sa propre rune." if focus is None else _FOCUS_TIP.format(rune=focus)
            )
            cells = [
                _cell(_strategy_label(focus), bold=row == 0, tip=tip),
                _cell(f"{len(runes)} sortes de runes" if focus is None else f"{_count(runes[focus])} × {_short(focus)}", tip=tip),
                _cell(kamas(round(value)), right=True, bold=row == 0),
                _cell(_signed(value - cost) if cost else "—", right=True,
                      color=_profit_color(value - cost) if cost else None),
                _cell("—" if threshold is None or not cost else f"{threshold:.0f} %", right=True),
                _cell("—" if focus is None else _signed(gap), right=True,
                      color=None if focus is None else _profit_color(gap)),
            ]
            for col, cell in enumerate(cells):
                table.setItem(row, col, cell)
            if row == 0:
                _paint_row(table, row, _BEST_BG)

    def _fill_lines(self, item, prices, coefficient, roll) -> None:
        table = self.lines_table
        table.blockSignals(True)
        table.setRowCount(len(item.lines))
        for row, line in enumerate(item.lines):
            count = line.weight(item.level, roll) * coefficient / 100 / line.rune_weight
            price = prices.get(line.rune)
            used = f"{line.roll(roll):g}".replace(".", ",")
            roll_text = used if line.low == line.high else f"{used}  ({line.low} à {line.high})"
            price_cell = _cell(
                "" if price is None else kamas(price), right=True,
                tip=f"Prix de {line.rune} — clique pour le modifier.",
            )
            price_cell.setFlags(price_cell.flags() | Qt.ItemFlag.ItemIsEditable)
            price_cell.setData(Qt.ItemDataRole.UserRole, line.rune)
            if price is None:
                price_cell.setBackground(_MISSING_BG)
                price_cell.setToolTip(f"Prix de {line.rune} inconnu — clique pour le saisir.")
            cells = [
                _cell(line.label),
                _cell(roll_text, right=True),
                _cell(line.rune),
                _cell(_count(count), right=True, tip="Nombre moyen : la partie décimale est la chance d'une rune de plus."),
                price_cell,
                _cell(kamas(round(count * (price or 0))), right=True),
            ]
            for col, cell in enumerate(cells):
                table.setItem(row, col, cell)
        table.blockSignals(False)

    def _fill_profits(self, values, best_focus, cost, coefficient) -> None:
        table = self.profit_table
        table.setHorizontalHeaderLabels(["Coefficient", _NO_FOCUS, _strategy_label(best_focus) if best_focus else "Focus"])
        best_100 = max(values.values())
        threshold = theory.break_even_coefficient(cost, best_100) if cost else None
        threshold_row = math.ceil(threshold) if threshold is not None and 1 <= threshold <= 4000 else None
        coefficients = sorted({*_COEFFICIENTS, coefficient, *([threshold_row] if threshold_row else [])})
        table.setRowCount(len(coefficients))
        for row, c in enumerate(coefficients):
            label = f"{c} %" + ("  ← actuel" if c == coefficient else "  ← seuil" if c == threshold_row else "")
            table.setItem(row, 0, _cell(label, right=True, bold=c in (coefficient, threshold_row)))
            for col, value_100 in ((1, values[None]), (2, values[best_focus] if best_focus else None)):
                if value_100 is None:
                    table.setItem(row, col, _cell("—", right=True))
                    continue
                profit = value_100 * c / 100 - cost
                table.setItem(row, col, _cell(_signed(profit), right=True, bold=c == coefficient,
                                              color=_profit_color(profit)))
            if c == coefficient:
                _paint_row(table, row, _CURRENT_BG)
        if coefficient in coefficients:
            table.scrollToItem(table.item(coefficients.index(coefficient), 0), QAbstractItemView.ScrollHint.PositionAtCenter)

    def _price_edited(self, cell: QTableWidgetItem) -> None:
        rune = cell.data(Qt.ItemDataRole.UserRole)
        price = parse_int(cell.text())
        if rune and price is not None:
            self.db.set_rune_price(rune, price)
            self.prices_changed.emit()
        self.refresh()
