"""Test de bout en bout de l'interface, sans affichage."""

import os
from pathlib import Path

import pytest
from PIL import Image

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSettings  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from brisage.db import Database  # noqa: E402
from brisage.parsing import parse_purchases  # noqa: E402
from brisage.ui.format import fold  # noqa: E402
from brisage.ui.main_window import MainWindow  # noqa: E402

FIXTURE = Path(__file__).parent / "fixtures" / "chat_achats.png"


def _settings(tmp_path) -> QSettings:
    """Réglages isolés, pour ne pas toucher aux préférences de l'utilisateur."""
    return QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def test_image_to_journal(app, tmp_path):
    db = Database(":memory:")
    window = MainWindow(db, _settings(tmp_path))
    tab = window.purchases_tab

    with Image.open(FIXTURE) as img:
        tab._import_image(img.copy())
    assert tab.table.rowCount() == 5
    assert "18\u202f942" in tab.total_label.text()

    # Même recherche que l'onglet Recherche : nom complet tapé sans casse → nom exact.
    tab.item_edit.textEdited.emit("coiffe du bouftou")
    assert tab.item_edit.text() == "Coiffe du Bouftou"
    tab.crafts_spin.setValue(2)
    assert tab.per_craft_label.text() == "9\u202f471 kamas"
    tab.add_to_journal()

    [entry] = db.entries()
    assert (entry.item_name, entry.crafts, entry.cost) == ("Coiffe du Bouftou", 2, 18_942)
    assert window.journal_tab.table.rowCount() == 1
    assert tab.table.rowCount() == 0


def test_several_overlapping_screenshots(app, tmp_path):
    tab = MainWindow(Database(":memory:"), _settings(tmp_path)).purchases_tab
    with Image.open(FIXTURE) as img:
        img = img.convert("RGB")
        w, h = img.size
        top, bottom = img.crop((0, 0, w, h * 3 // 5)), img.crop((0, h * 2 // 5, w, h))
    tab._import_image(bottom)
    tab._import_image(top)
    assert tab.table.rowCount() == 5
    assert "18\u202f942" in tab.total_label.text()
    assert "ignorée" in tab.status.text()

    # La même capture collée une seconde fois n'ajoute rien.
    tab._import_image(top)
    assert tab.table.rowCount() == 5


CONCASSAGE = Path(__file__).parent / "fixtures" / "concassage_1.png"
RUNES = ["Rune Fo", "Rune Sa", "Rune Ine", "Rune Ré Neutre", "Rune Ré Air", "Rune Ré Feu"]
PRICES = [1000, 200, 300, 50, 60, 70]


def test_brisage_learn_save_and_assign(app, tmp_path):
    from brisage.ui.brisage_tab import _PRICE, _RUNE

    db = Database(":memory:")
    window = MainWindow(db, _settings(tmp_path))
    tab = window.brisage_tab
    with Image.open(CONCASSAGE) as img:
        image = img.convert("RGB")

    # Premier brisage : icônes inconnues, l'utilisateur les nomme et donne les prix.
    assert tab._analyze(image)
    [editor] = tab.editors
    assert editor.item_edit.text() == "La Bertheuze"
    assert set(editor.missing()) == {"nom de rune", "prix"}
    for i, (name, price) in enumerate(zip(RUNES, PRICES)):
        editor.table.cellWidget(i, _RUNE).setCurrentText(name)
        editor.table.item(i, _PRICE).setText(str(price))
    assert editor.missing() == []
    expected = sum(q * p for q, p in zip([10, 4, 3, 23, 36, 44], PRICES))
    assert editor.value() == expected
    tab.save()
    assert tab.editors == []

    # Deuxième brisage : tout est reconnu et enregistré automatiquement.
    tab.auto_save_check.setChecked(True)
    assert tab._analyze(image)
    assert tab.editors == []
    results = db.results(unassigned_only=True)
    assert [r.value for r in results] == [expected, expected]
    assert {r.item_name for r in results} == {"La Bertheuze"}
    assert db.rune_prices()["Rune Fo"][0] == 1000

    # Attribution à la ligne du journal du même objet.
    entry_id = db.add_entry("La Bertheuze", 2, [])
    journal = window.journal_tab
    journal.refresh()
    assert journal.results_table.rowCount() == 2
    journal.results_table.selectRow(0)
    assert journal.table.item(journal.table.currentRow(), 1).text() == "La Bertheuze"
    journal._assign_selected()
    journal.results_table.selectRow(0)
    journal._assign_selected()
    [entry] = db.entries()
    assert entry.id == entry_id and entry.kamas_obtained == 2 * expected
    assert journal.table.item(0, 5).text() == "91 %"
    assert journal.results_table.rowCount() == 0


def test_same_item_broken_three_times(app, tmp_path):
    from brisage.ui.brisage_tab import _PRICE, _RUNE

    db = Database(":memory:")
    window = MainWindow(db, _settings(tmp_path))
    tab = window.brisage_tab
    with Image.open(Path(__file__).parent / "fixtures" / "concassage_3_objets.png") as img:
        assert tab._analyze(img.convert("RGB"))
    assert [(e.item_edit.text(), e.coef_spin.value()) for e in tab.editors] == [
        ("Coiffe de Daïgoro", 103),
        ("Coiffe de Daïgoro", 102),
        ("Coiffe de Daïgoro", 102),
    ]

    # La rune et son prix, saisis une fois, valent pour les trois lignes.
    first = tab.editors[0]
    first.table.cellWidget(0, _RUNE).setCurrentText("Rune Ine")
    first.table.item(0, _PRICE).setText("1 500")
    assert all(e.missing() == [] for e in tab.editors)
    assert [e.value() for e in tab.editors] == [31 * 1500, 33 * 1500, 31 * 1500]
    tab.save()

    entry_id = db.add_entry("Coiffe de Daïgoro", 3, [])
    journal = window.journal_tab
    journal.refresh()
    for _ in range(3):
        journal.results_table.selectRow(0)
        journal._assign_selected()
    [entry] = db.entries()
    assert entry.id == entry_id and entry.kamas_obtained == 95 * 1500
    assert journal.table.item(0, 5).text() == "102 % (102–103)"


def test_prices_from_hdv_window(app, tmp_path, monkeypatch):
    from brisage.ui import sound
    from brisage.vision.hdv import PRICE_MODES

    played = []
    monkeypatch.setattr(sound, "play", played.append)

    db = Database(":memory:")
    window = MainWindow(db, _settings(tmp_path))
    tab = window.prices_tab
    assert tab.watcher.timer.interval() == 100
    fixtures = Path(__file__).parent / "fixtures"
    for name in ("hdv_rune_vi.png", "hdv_rune_cri.png", "hdv_rune_vi.png"):
        with Image.open(fixtures / name) as img:
            tab._read(img.convert("RGB"), quiet=True)

    # Moyenne des lots hors valeurs aberrantes ; relevé identique non répété.
    assert {n: p for n, (p, _) in db.rune_prices().items()} == {"Rune Vi": 159, "Rune Cri": 2350}
    assert len(db.conn.execute("SELECT * FROM rune_quotes").fetchall()) == 2
    # Un son par nouveau prix enregistré : le dernier relevé de Rune Vi est nouveau (après Rune Cri).
    assert played == [sound.SUCCESS] * 3
    assert tab.last_reading.text().startswith("✓ Rune Vi : 159 kamas enregistré")
    with Image.open(fixtures / "hdv_rune_vi.png") as img:
        tab._read(img.convert("RGB"), quiet=True)  # même fenêtre relue (survol) : pas de nouveau son
    assert len(played) == 3

    # Sans son si désactivé.
    tab.sound_check.setChecked(False)
    with Image.open(fixtures / "hdv_rune_cri.png") as img:
        tab._read(img.convert("RGB"), quiet=True)
    assert len(played) == 3
    tab.sound_check.setChecked(True)

    # Un prix saisi à la main n'est pas écrasé par un changement de mode.
    db.set_rune_price("Rune Cri", 3000)
    tab.mode_combo.setCurrentIndex(list(PRICE_MODES).index("min_unit"))
    assert db.rune_prices()["Rune Vi"][0] == 116
    assert db.rune_prices()["Rune Cri"][0] == 3000

    # Une fenêtre qui n'est pas une fenêtre d'achat est ignorée.
    with Image.open(CONCASSAGE) as img:
        tab._read(img.convert("RGB"), quiet=True)
    assert len(db.rune_prices()) == 2


def test_capture_rgb_with_row_padding():
    from PySide6.QtGui import QColor, QImage

    from brisage.ui.screen import qimage_to_pil

    image = QImage(3, 2, QImage.Format.Format_ARGB32)
    image.fill(QColor("red"))
    image.setPixelColor(2, 1, QColor("blue"))
    result = qimage_to_pil(image)
    assert result.getpixel((0, 0)) == (255, 0, 0)
    assert result.getpixel((2, 1)) == (0, 0, 255)


def test_zone_watcher_emits_once_per_stable_image(app, tmp_path):
    from brisage.ui.watcher import ZoneWatcher

    # Signature de chaque capture successive ; None = rien d'intéressant à l'écran.
    signatures = iter([None, "A", "A", "A", "B", "A", "B", "B", None, "A", "A"])
    current = {}

    def grab():
        current["sig"] = next(signatures)
        image = Image.new("RGB", (8, 8))
        image.putpixel((0, 0), (255, 255, 255))  # pas une capture vide
        return image

    watcher = ZoneWatcher(_settings(tmp_path), "zone", "", signature=lambda _image: current["sig"])
    watcher.grab = grab
    emitted = []
    watcher.new_image.connect(lambda _image: emitted.append(current["sig"]))
    assert watcher.timer.interval() == 1000
    for _ in range(7):
        watcher._tick()
    assert emitted == ["A"]  # Les deux B ne sont pas consécutifs.
    for _ in range(4):
        watcher._tick()
    # A une fois stable, puis B, puis A à nouveau après la fermeture de la fenêtre.
    assert emitted == ["A", "B", "A"]


def test_search_tab_profitability(app, tmp_path):
    from brisage.db import RuneLine
    from brisage.theory import items

    db = Database(":memory:")
    for rune, price in {"Rune Vi": 100, "Rune Ine": 50, "Rune Age": 40, "Rune So": 500}.items():
        db.set_rune_price(rune, price)
    # Historique : dernier coût par craft et dernier coefficient de l'objet.
    db.add_entry("La Bertheuze", 2, parse_purchases("10 x [Os] (30 000 kamas)"))
    db.add_result([RuneLine("Rune Vi", 1, 100)], "La Bertheuze", 91, 1)
    window = MainWindow(db, _settings(tmp_path))
    tab = window.search_tab

    # Page d'accueil : objets du journal proposés.
    assert tab.pages.currentIndex() == 0
    assert "La Bertheuze" in [tab.suggestions.itemAt(i).widget().text()
                              for i in range(tab.suggestions.count()) if tab.suggestions.itemAt(i).widget()]

    # Un nom complet tapé suffit, sans passer par la liste.
    tab.item_edit.textEdited.emit("la bertheuze")
    assert tab.item.name == "La Bertheuze" and tab.pages.currentIndex() == 1
    assert (tab.cost_edit.value(), tab.coef_spin.value()) == (15_000, 91)
    assert "dernier craft" in tab.prefill_label.text()
    assert "Rune Ré Per Terre" in tab.missing_label.text()

    # Valeur proportionnelle au coefficient : seuil de rentabilité = coût / valeur à 100 %.
    item = items()["La Bertheuze"]
    prices = {n: p for n, (p, _) in db.rune_prices().items()}
    value = lambda f, roll="moyen": sum(c * prices.get(r, 0) for r, c in item.runes(100, f, roll).items())
    best = max([None, *item.focus_options()], key=value)
    assert tab.tiles["threshold"].value.text() == f"{15_000 / value(best) * 100:.0f} %"
    assert tab.tiles["best"].value.text() == ("Sans focus" if best is None else f"Focus {best.removeprefix('Rune ')}")
    assert "jet moyen" in tab.tiles["value"].detail.text()
    assert tab.strategies_table.rowCount() == 1 + len(item.focus_options())
    assert tab.strategies_table.item(0, 0).text() == tab.tiles["best"].value.text()
    # Lignes du coefficient actuel et du seuil ajoutées au tableau des bénéfices.
    coefs = [tab.profit_table.item(r, 0).text() for r in range(tab.profit_table.rowCount())]
    assert "91 %  ← actuel" in coefs and any(c.endswith("← seuil") for c in coefs)

    # Un prix saisi dans le tableau des effets devient le prix courant de la rune.
    row = next(r for r in range(tab.lines_table.rowCount()) if tab.lines_table.item(r, 2).text() == "Rune Ré Per Terre")
    tab.lines_table.item(row, 4).setText("1 200")
    assert db.rune_prices()["Rune Ré Per Terre"][0] == 1200
    assert "Rune Ré Per Terre" not in tab.missing_label.text()

    # Prix d'achat en raccourci.
    tab.cost_edit.textEdited.emit("30k")
    assert tab.cost_edit.value() == 30_000 and "30\u202f000" in tab.tiles["profit"].detail.text()

    # Jet parfait : plus de runes, donc un seuil de rentabilité plus bas.
    average_threshold = int(tab.tiles["threshold"].value.text().rstrip(" %"))
    tab.roll_combo.setCurrentIndex(tab.roll_combo.findData("max"))
    assert "jet parfait" in tab.tiles["value"].detail.text()
    assert int(tab.tiles["threshold"].value.text().rstrip(" %")) < average_threshold
    vi_row = next(r for r in range(tab.lines_table.rowCount()) if tab.lines_table.item(r, 2).text() == "Rune Vi")
    assert tab.lines_table.item(vi_row, 1).text() == "120  (81 à 120)"

    # Objet inconnu : suggestions de noms proches.
    tab.item_edit.setText("Bertheuz")
    tab.select_item("Bertheuz")
    assert tab.item is None and tab.pages.currentIndex() == 0
    assert "Bertheuz" in tab.empty_title.text()
    assert tab.suggestions.count() > 2


def test_search_fields_ignore_accents(app, tmp_path):
    window = MainWindow(Database(":memory:"), _settings(tmp_path))

    # Recherche d'objet : « necrotique » trouve les objets en « Nécrotique ».
    edit = window.search_tab.item_edit
    edit.textEdited.emit("necrotique")
    completer = edit.completer()
    names = [completer.completionModel().index(r, 0).data(completer.completionRole())
             for r in range(completer.completionModel().rowCount())]
    assert names and all("nécrotique" in n.casefold() for n in names)

    # Nom complet tapé sans accents : nom exact retrouvé.
    name = names[0]
    edit.textEdited.emit(fold(name))
    assert window.search_tab.item.name == name and edit.text() == name

    # Filtre des prix de runes.
    prices = window.prices_tab
    prices.filter_edit.setText("re per")
    visible = [prices.table.item(r, 0).text() for r in range(prices.table.rowCount()) if not prices.table.isRowHidden(r)]
    assert "Rune Ré Per Terre" in visible
