import sys
from pathlib import Path

import pytest
from PIL import Image

from brisage.db import Database
from brisage.runes import match_rune_name
from brisage.vision.hdv import RuneQuote, _infer_missing_lots, quote_price, read_purchase_window, trimmed_mean

FIXTURES = Path(__file__).parent / "fixtures"
VI = RuneQuote("Rune Vi", 163, {1: 116, 10: 1582, 100: 15938, 1000: 159998})
CRI = RuneQuote("Rune Cri", 2443, {1: 2307, 10: 23043, 100: 238967, 1000: 2399994})


@pytest.mark.skipif(sys.platform != "darwin", reason="Apple Vision requis")
@pytest.mark.parametrize(
    "fixture, expected",
    [("hdv_rune_vi.png", VI), ("hdv_rune_cri.png", CRI)],  # Cri : lot de 1 000 en rouge
)
@pytest.mark.parametrize("scale", [0.5, 1.0, 1.5])
def test_read_purchase_window(fixture, expected, scale):
    with Image.open(FIXTURES / fixture) as img:
        image = img.convert("RGB")
    image = image.resize((int(image.width * scale), int(image.height * scale)), Image.LANCZOS)
    assert read_purchase_window(image) == expected


@pytest.mark.skipif(sys.platform != "darwin", reason="Apple Vision requis")
def test_other_windows_are_ignored():
    with Image.open(FIXTURES / "concassage_1.png") as img:
        assert read_purchase_window(img) is None


def test_trimmed_mean_drops_outliers():
    # Lot de 1 à 116 contre ~159 pour les autres : écarté.
    assert quote_price(VI) == 159
    assert quote_price(CRI) == 2350
    assert trimmed_mean([100, 104, 300]) == 102
    assert trimmed_mean([100]) == 100


def test_price_modes():
    assert quote_price(VI, "min_unit") == 116
    assert quote_price(VI, "lot_10") == 158
    assert quote_price(VI, "average") == 163
    assert quote_price(RuneQuote("Rune Vi", None, {1: 116}), "lot_100") is None
    assert quote_price(RuneQuote("Rune Vi")) is None


def test_missing_lot_size_is_inferred():
    rows = [(None, 116), (10, 1582), (100, 15938), (1000, 159998)]
    assert [lot for lot, _ in _infer_missing_lots(rows)] == [1, 10, 100, 1000]
    # Ambigu : deux lots illisibles pour une seule taille possible n'est pas complété.
    assert _infer_missing_lots([(None, 1), (None, 2), (1000, 3)])[0][0] is None


def test_rune_name_matching():
    assert match_rune_name("rune  vi") == "Rune Vi"
    assert match_rune_name("Rune Ra Vi") == "Rune Ra Vi"
    assert match_rune_name("Rune Pa Vix") is None
    assert match_rune_name("Rune Perso", extra=["Rune Perso"]) == "Rune Perso"


def test_quotes_history_and_price_source():
    db = Database(":memory:")
    db.add_rune_quote("Rune Vi", RuneQuote("Rune Vi", 150, {1: 100}))
    db.add_rune_quote("Rune Vi", VI)
    assert db.latest_rune_quotes() == {"Rune Vi": VI}
    db.set_rune_price("Rune Vi", 159, source="hdv")
    db.set_rune_price("Rune Fo", 1000)
    assert db.rune_price_sources() == {"Rune Vi": "hdv", "Rune Fo": "manuel"}
