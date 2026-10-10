import sqlite3
import sys
from pathlib import Path

import pytest
from PIL import Image

from brisage.db import Database
from brisage.vision.concassage import analyze
from brisage.vision.library import RuneLibrary

pytestmark = pytest.mark.skipif(sys.platform != "darwin", reason="Apple Vision requis")

FIXTURE = Path(__file__).parent / "fixtures" / "concassage_1.png"
# Huit runes sur deux lignes pour un seul objet ; la rune verte n'affiche pas de quantité.
FIXTURE_TWO_LINES = Path(__file__).parent / "fixtures" / "concassage_2_lignes.png"
# Onze runes sur deux lignes ; le « 6 » posé sur une icône claire n'a qu'un pixel
# d'épaisseur sur une capture réduite.
FIXTURE_LIGHT_ICON = Path(__file__).parent / "fixtures" / "concassage_minotoror.png"
# Une seule rune, nom avec tréma, coefficient à trois chiffres.
FIXTURE_ONE_RUNE = Path(__file__).parent / "fixtures" / "concassage_une_rune.png"
QUANTITIES = [10, 4, 3, 23, 36, 44]
# Noms fictifs : seule compte la distinction entre les icônes.
NAMES = ["Rune A", "Rune B", "Rune C", "Rune D", "Rune E", "Rune F"]


@pytest.fixture(scope="module")
def image():
    with Image.open(FIXTURE) as img:
        return img.convert("RGB")


def _scaled(image, scale):
    return image.resize((int(image.width * scale), int(image.height * scale)), Image.LANCZOS)


@pytest.mark.parametrize("scale", [0.6, 0.75, 0.9, 1.0, 1.5, 2.0])
def test_analyze(image, scale):
    [row] = analyze(_scaled(image, scale))
    assert row.item_name == "La Bertheuze"
    assert row.coefficient == 91
    assert row.item_count == 1
    assert [s.quantity for s in row.slots] == QUANTITIES
    assert not row.low_resolution


@pytest.mark.parametrize("scale", [0.6, 1.0, 1.5])
def test_runes_on_two_lines_belong_to_one_item(scale):
    with Image.open(FIXTURE_TWO_LINES) as img:
        [row] = analyze(_scaled(img.convert("RGB"), scale))
    assert (row.item_name, row.coefficient, row.item_count) == ("Coiffennex", 106, 1)
    assert [s.quantity for s in row.slots] == [25, 3, 5, 64, 1, 4, 6, 14]


@pytest.mark.parametrize("scale", [0.6, 0.75, 0.9, 1.0, 1.5, 2.0])
def test_thin_digit_on_light_icon(scale):
    with Image.open(FIXTURE_LIGHT_ICON) as img:
        [row] = analyze(_scaled(img.convert("RGB"), scale))
    assert (row.item_name, row.coefficient, row.item_count) == ("Ceinture du Minotoror", 42, 1)
    assert [s.quantity for s in row.slots] == [7, 6, 22, 1, 7, 2, 5, 16, 1, 2, 5]
    assert not row.low_resolution


@pytest.mark.parametrize("scale", [0.6, 0.75, 0.9, 1.0, 1.5, 2.0])
def test_single_rune(scale):
    with Image.open(FIXTURE_ONE_RUNE) as img:
        [row] = analyze(_scaled(img.convert("RGB"), scale))
    assert (row.item_name, row.coefficient, row.item_count) == ("Coiffe de Daïgoro", 103, 1)
    assert [s.quantity for s in row.slots] == [32]


@pytest.mark.parametrize("scale", [0.6, 0.75, 0.9, 1.0, 1.5, 2.0])
def test_same_item_on_three_rows(scale):
    with Image.open(Path(__file__).parent / "fixtures" / "concassage_3_objets.png") as img:
        rows = analyze(_scaled(img.convert("RGB"), scale))
    assert [(r.item_name, r.coefficient, r.item_count) for r in rows] == [
        ("Coiffe de Daïgoro", 103, 1),
        ("Coiffe de Daïgoro", 102, 1),
        ("Coiffe de Daïgoro", 102, 1),
    ]
    assert [[s.quantity for s in r.slots] for r in rows] == [[31], [33], [31]]


@pytest.mark.parametrize("scale", [0.6, 0.7, 0.75, 0.8, 0.9, 1.0, 1.5, 2.0])
def test_digit_next_to_white_icon(scale):
    # Le « 7 » touche la coquille blanche de l'icône ; à 0,8 le « 35 » était lu « 55 ».
    with Image.open(Path(__file__).parent / "fixtures" / "concassage_craquelocape.png") as img:
        [row] = analyze(_scaled(img.convert("RGB"), scale))
    assert (row.item_name, row.coefficient, row.item_count) == ("Craquelocape Légendaire", 69, 1)
    assert [s.quantity for s in row.slots] == [3, 7, 20, 14, 35, 16, 4]


def test_no_window():
    assert analyze(Image.new("RGB", (400, 300), (20, 20, 30))) == []


def test_low_resolution_is_flagged(image):
    [row] = analyze(_scaled(image, 0.45))
    assert row.low_resolution


def test_library_learns_and_recognizes_across_scales(image):
    db = Database(":memory:")
    library = RuneLibrary(db)
    [row] = analyze(image)
    library.identify_rows([row])
    assert all(s.rune_name is None for s in row.slots)

    for slot, name in zip(row.slots, NAMES):
        library.learn(slot, name)

    # Rechargée depuis la base, la bibliothèque reconnaît chaque rune, même
    # les trois runes sombres qui ne diffèrent que par la couleur des reflets.
    library = RuneLibrary(db)
    for scale in (0.6, 0.9, 1.5):
        [other] = analyze(_scaled(image, scale))
        library.identify_rows([other])
        assert [s.rune_name for s in other.slots] == NAMES


def test_library_never_confuses_runes():
    # Onze runes distinctes (un résultat ne liste jamais deux fois la même), dont
    # deux tourbillons gris et deux runes sombres très proches.
    with Image.open(FIXTURE_LIGHT_ICON) as img:
        image = img.convert("RGB")
    db = Database(":memory:")
    library = RuneLibrary(db)
    [row] = analyze(image)
    names = [f"Rune {i}" for i in range(len(row.slots))]
    for slot, name in zip(row.slots, names):
        library.learn(slot, name)

    library = RuneLibrary(db)
    [same] = analyze(image)
    library.identify_rows([same])
    assert [s.rune_name for s in same.slots] == names
    # À une autre échelle, une rune peut rester inconnue (à renommer une fois),
    # mais n'est jamais prise pour une autre.
    for scale in (0.6, 0.75, 0.9, 1.5):
        [other] = analyze(_scaled(image, scale))
        library.identify_rows([other])
        assert all(s.rune_name in (None, name) for s, name in zip(other.slots, names))


def test_migration_adds_result_columns(tmp_path):
    path = tmp_path / "old.db"
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE brisage_results (id INTEGER PRIMARY KEY, created_at TEXT NOT NULL, entry_id INTEGER)")
    conn.execute("INSERT INTO brisage_results (created_at) VALUES ('2026-10-08T00:00:00')")
    conn.commit()
    conn.close()

    db = Database(path)
    [result] = db.results()
    assert (result.item_name, result.coefficient, result.item_count, result.value) == (None, None, None, 0)
