"""Thème clair de l'application, identique sur macOS et Windows.

Le style natif de Windows est très blanc et peu contrasté : on utilise le style
Fusion, une palette claire mais nuancée (fond gris, tableaux et cartes blancs
bien délimités, texte foncé) et une feuille de style commune. Les couleurs
sémantiques (bénéfice, perte, avertissement…) sont définies ici pour que les
onglets restent cohérents entre eux.
"""

from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication, QWidget

# --- Couleurs de base ---------------------------------------------------------
WINDOW = "#e9ecf1"  # fond de la fenêtre : gris doux, pour détacher les zones blanches
SURFACE = "#ffffff"  # tableaux, champs de saisie, cartes
SURFACE_ALT = "#f3f5f8"  # lignes alternées
RAISED = "#f7f8fa"  # boutons
RAISED_HOVER = "#e4e8ee"
HEADER = "#dde2ea"  # en-têtes de tableau
BORDER = "#b9c1cd"
GRID = "#dde1e7"  # quadrillage intérieur des tableaux, plus discret que les bordures
TEXT = "#1b2330"
MUTED = "#4f5967"  # texte secondaire, contraste suffisant sur fond gris comme sur blanc
DISABLED = "#8c94a1"
ACCENT = "#a8650f"  # or des kamas, assombri pour rester lisible : onglet actif, bouton principal
ACCENT_HOVER = "#93570b"
ACCENT_TEXT = "#ffffff"
SELECTION = "#cfe0f7"

# --- Couleurs sémantiques -----------------------------------------------------
GREEN = "#1b7f45"
RED = "#c3332f"
AMBER = "#9a5d00"
BLUE = "#2462c2"

# Fonds de ligne translucides.
GREEN_BG = QColor(27, 127, 69, 45)
RED_BG = QColor(195, 51, 47, 45)
BLUE_BG = QColor(36, 98, 194, 45)
CLEAR_BG = QColor(0, 0, 0, 0)


def rgba(color: QColor) -> str:
    return f"rgba({color.red()}, {color.green()}, {color.blue()}, {color.alpha()})"


_STYLESHEET = f"""
QWidget {{
    font-size: 13px;
}}
QToolTip {{
    color: {TEXT};
    background: {RAISED};
    border: 1px solid {BORDER};
    padding: 4px 6px;
}}

/* Onglets */
QTabWidget::pane {{
    border: 1px solid {BORDER};
    border-radius: 6px;
    top: -1px;
    background: {WINDOW};
}}
QTabBar::tab {{
    color: {MUTED};
    background: transparent;
    padding: 8px 18px;
    margin-right: 2px;
    border: 1px solid transparent;
    border-bottom: 3px solid transparent;
    font-weight: bold;
}}
QTabBar::tab:hover {{
    color: {TEXT};
    background: {RAISED_HOVER};
}}
QTabBar::tab:selected {{
    color: {TEXT};
    background: {SURFACE};
    border-bottom: 3px solid {ACCENT};
}}

/* Boutons */
QPushButton {{
    color: {TEXT};
    background: {RAISED};
    border: 1px solid {BORDER};
    border-radius: 5px;
    padding: 6px 14px;
}}
QPushButton:hover {{
    background: {RAISED_HOVER};
}}
QPushButton:pressed {{
    background: {HEADER};
}}
QPushButton:disabled {{
    color: {DISABLED};
    background: {WINDOW};
}}
QPushButton:default {{
    color: {ACCENT_TEXT};
    background: {ACCENT};
    border: 1px solid {ACCENT};
}}
QPushButton:default:hover {{
    background: {ACCENT_HOVER};
}}

/* Tableaux */
QTableView {{
    background: {SURFACE};
    alternate-background-color: {SURFACE_ALT};
    border: 1px solid {BORDER};
    border-radius: 4px;
    gridline-color: {GRID};
    selection-background-color: {SELECTION};
    selection-color: {TEXT};
}}
QHeaderView::section {{
    color: {TEXT};
    background: {HEADER};
    border: none;
    border-right: 1px solid {BORDER};
    border-bottom: 1px solid {BORDER};
    padding: 5px 8px;
    font-weight: bold;
}}
QTableCornerButton::section {{
    background: {HEADER};
    border: none;
}}

QScrollArea {{
    border: 1px solid {BORDER};
    border-radius: 4px;
}}
QSplitter::handle {{
    background: transparent;
}}
QSplitter::handle:hover {{
    background: {BORDER};
}}

/* Cartes : chiffres clés, résultats de brisage */
QFrame#tile, QGroupBox {{
    background: {SURFACE};
    border: 1px solid {BORDER};
    border-radius: 8px;
}}
QFrame#tile QLabel, QGroupBox QLabel {{
    background: transparent;
}}
QGroupBox {{
    margin-top: 0;
    padding: 4px;
}}

/* Rôles de texte (propriété « role ») */
QLabel[role="muted"] {{
    color: {MUTED};
}}
QLabel[role="caption"] {{
    color: {MUTED};
    font-size: 11px;
    font-weight: bold;
}}
QLabel[role="heading"] {{
    font-size: 15px;
    font-weight: bold;
}}
QLabel[role="total"] {{
    color: {ACCENT};
    font-size: 17px;
    font-weight: bold;
}}
QLabel[role="title"] {{
    font-size: 20px;
    font-weight: bold;
}}
QLabel[role="warning"] {{
    color: {AMBER};
}}
QLabel[role="alert"] {{
    color: {TEXT};
    background: {rgba(RED_BG)};
    border: 1px solid {RED};
    border-radius: 6px;
    padding: 6px 10px;
}}
"""


def set_role(widget: QWidget, role: str) -> QWidget:
    """Applique un rôle de texte défini dans la feuille de style (« muted », « total »…)."""
    widget.setProperty("role", role)
    widget.style().unpolish(widget)
    widget.style().polish(widget)
    return widget


def palette() -> QPalette:
    p = QPalette()
    roles = {
        QPalette.ColorRole.Window: WINDOW,
        QPalette.ColorRole.WindowText: TEXT,
        QPalette.ColorRole.Base: SURFACE,
        QPalette.ColorRole.AlternateBase: SURFACE_ALT,
        QPalette.ColorRole.ToolTipBase: RAISED,
        QPalette.ColorRole.ToolTipText: TEXT,
        QPalette.ColorRole.PlaceholderText: DISABLED,
        QPalette.ColorRole.Text: TEXT,
        QPalette.ColorRole.Button: RAISED,
        QPalette.ColorRole.ButtonText: TEXT,
        QPalette.ColorRole.BrightText: RED,
        QPalette.ColorRole.Light: SURFACE,
        QPalette.ColorRole.Midlight: RAISED_HOVER,
        QPalette.ColorRole.Mid: BORDER,
        QPalette.ColorRole.Dark: "#8c94a1",
        QPalette.ColorRole.Shadow: "#5b6370",
        QPalette.ColorRole.Highlight: SELECTION,
        QPalette.ColorRole.HighlightedText: TEXT,
        QPalette.ColorRole.Link: BLUE,
        QPalette.ColorRole.LinkVisited: BLUE,
    }
    for role, color in roles.items():
        p.setColor(role, QColor(color))
    for role in (QPalette.ColorRole.WindowText, QPalette.ColorRole.Text, QPalette.ColorRole.ButtonText):
        p.setColor(QPalette.ColorGroup.Disabled, role, QColor(DISABLED))
    return p


def apply(app: QApplication) -> None:
    app.setStyle("Fusion")
    app.setPalette(palette())
    app.setStyleSheet(_STYLESHEET)
