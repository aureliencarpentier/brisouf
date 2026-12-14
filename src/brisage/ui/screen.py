"""Sélection d'une zone de l'écran et capture de cette zone."""

from PIL import Image
from PySide6.QtCore import QPoint, QRect, Qt, Signal
from PySide6.QtGui import QColor, QCursor, QGuiApplication, QImage, QPainter, QPen
from PySide6.QtWidgets import QWidget


def qimage_to_pil(qimage: QImage) -> Image.Image:
    # Qt aligne chaque ligne sur 4 octets. frombytes copie les pixels avant
    # la destruction du QImage, sans compression PNG intermédiaire.
    rgb = qimage.convertToFormat(QImage.Format.Format_RGB888)
    return Image.frombytes(
        "RGB", (rgb.width(), rgb.height()), rgb.constBits(), "raw", "RGB", rgb.bytesPerLine()
    )


def grab_zone(rect: QRect) -> Image.Image | None:
    """Capture une zone (coordonnées globales, en points) à la résolution native de l'écran.

    Sur macOS, l'autorisation « Enregistrement de l'écran » est nécessaire pour
    voir le contenu des autres applications.
    """
    screen = QGuiApplication.screenAt(rect.center())
    if screen is None:
        return None
    geo = screen.geometry()
    pixmap = screen.grabWindow(0, rect.x() - geo.x(), rect.y() - geo.y(), rect.width(), rect.height())
    if pixmap.isNull():
        return None
    return qimage_to_pil(pixmap.toImage())


class ZoneSelector(QWidget):
    """Voile plein écran sur lequel on trace un rectangle à la souris (Échap pour annuler)."""

    selected = Signal(QRect)

    def __init__(self, hint: str):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setCursor(Qt.CursorShape.CrossCursor)
        screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        self.setGeometry(screen.geometry())
        self.hint = hint
        self._origin: QPoint | None = None
        self._current: QPoint | None = None

    def _rect(self) -> QRect:
        return QRect(self._origin, self._current).normalized()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(0, 0, 0, 90))
        if self._origin and self._current:
            rect = self._rect()
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Clear)
            painter.fillRect(rect, Qt.GlobalColor.transparent)
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
            painter.setPen(QPen(QColor("#4da3ff"), 2))
            painter.drawRect(rect)
        else:
            painter.setPen(QColor("white"))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, f"{self.hint}\n(Échap pour annuler)")

    def mousePressEvent(self, event):
        self._origin = self._current = event.position().toPoint()
        self.update()

    def mouseMoveEvent(self, event):
        if self._origin:
            self._current = event.position().toPoint()
            self.update()

    def mouseReleaseEvent(self, _event):
        if self._origin:
            rect = self._rect()
            self.close()
            if rect.width() > 20 and rect.height() > 20:
                self.selected.emit(rect.translated(self.geometry().topLeft()))

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.close()
