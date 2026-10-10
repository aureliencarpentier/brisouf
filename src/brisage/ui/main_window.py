from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QMainWindow, QTabWidget

from brisage.db import Database
from brisage.ui.brisage_tab import BrisageTab
from brisage.ui.journal_tab import JournalTab
from brisage.ui.prices_tab import PricesTab
from brisage.ui.purchases_tab import PurchasesTab
from brisage.ui.search_tab import SearchTab
from brisage.vision.library import RuneLibrary


class MainWindow(QMainWindow):
    def __init__(self, db: Database, settings: QSettings | None = None):
        super().__init__()
        settings = settings or QSettings("Brisage", "Brisage")
        self.setWindowTitle("Brisouf")
        self.resize(1000, 700)

        self.purchases_tab = PurchasesTab(db)
        self.brisage_tab = BrisageTab(db, RuneLibrary(db), settings)
        self.journal_tab = JournalTab(db)
        self.prices_tab = PricesTab(db, settings)
        self.search_tab = SearchTab(db)

        tabs = QTabWidget()
        tabs.addTab(self.purchases_tab, "Achats")
        tabs.addTab(self.brisage_tab, "Brisage")
        tabs.addTab(self.journal_tab, "Journal")
        tabs.addTab(self.prices_tab, "Prix des runes")
        tabs.addTab(self.search_tab, "Recherche")
        self.tabs = tabs
        self.setCentralWidget(tabs)

        self.purchases_tab.entry_added.connect(self.journal_tab.refresh)
        self.purchases_tab.entry_added.connect(lambda: tabs.setCurrentWidget(self.journal_tab))
        self.brisage_tab.result_saved.connect(self.journal_tab.refresh)
        self.brisage_tab.result_saved.connect(self.prices_tab.refresh)
        self.prices_tab.prices_changed.connect(self.search_tab.refresh)
        self.search_tab.prices_changed.connect(self.prices_tab.refresh)
