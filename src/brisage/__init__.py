import sys
from importlib.resources import files


def main() -> None:
    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import QApplication

    from brisage.db import Database
    from brisage.ui import theme
    from brisage.ui.main_window import MainWindow

    app = QApplication(sys.argv)
    app.setApplicationName("Brisouf")
    theme.apply(app)
    app.setWindowIcon(QIcon(str(files("brisage.data").joinpath("icon.png"))))
    db = Database()
    window = MainWindow(db)
    window.show()
    code = app.exec()
    db.close()
    sys.exit(code)
