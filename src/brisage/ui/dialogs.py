"""Boîtes de message non natives.

Sur macOS 27, l'alerte native (NSAlert) utilisée par QMessageBox plante en
dessinant son icône (NSException dans CoreUI). On force donc le rendu Qt.
"""

from PySide6.QtWidgets import QMessageBox, QWidget

_Btn = QMessageBox.StandardButton


def _box(parent: QWidget, icon: QMessageBox.Icon, title: str, text: str, buttons=_Btn.Ok) -> _Btn:
    box = QMessageBox(icon, title, text, buttons, parent)
    box.setOption(QMessageBox.Option.DontUseNativeDialog)
    return _Btn(box.exec())


def information(parent: QWidget, title: str, text: str) -> None:
    _box(parent, QMessageBox.Icon.Information, title, text)


def warning(parent: QWidget, title: str, text: str) -> None:
    _box(parent, QMessageBox.Icon.Warning, title, text)


def confirm(parent: QWidget, title: str, text: str) -> bool:
    return _box(parent, QMessageBox.Icon.Question, title, text, _Btn.Yes | _Btn.No) == _Btn.Yes
