import pytest

from brisage.theory import break_even_coefficient, items, runes_value

# Vrais brisages (captures tests/fixtures/concassage_*.png et journal de l'utilisateur).
OBSERVED = {
    ("La Bertheuze", 91): {
        "Rune Vi": 23, "Rune Ine": 44, "Rune Age": 36, "Rune So": 10,
        "Rune Ré Per Terre": 4, "Rune Ré Per Eau": 3,
    },
    ("Coiffennex", 106): {
        "Rune Sa": 25, "Rune Cri": 3, "Rune Do Air": 5, "Rune Age": 64, "Rune Invo": 1,
        "Rune Ré Per Feu": 4, "Rune Fui": 6, "Rune Vi": 14,
    },
}


@pytest.mark.parametrize("item_name, coefficient", OBSERVED)
def test_formula_matches_real_brisages(item_name, coefficient):
    item = items()[item_name]
    observed = OBSERVED[item_name, coefficient]
    assert set(item.runes(coefficient)) == set(observed)
    rate = coefficient / 100
    for line in item.lines:
        low = int(line.weight(item.level, line.low) * rate / line.rune_weight)
        high = int(line.weight(item.level, line.high) * rate / line.rune_weight) + 1
        assert low <= observed[line.rune] <= high, line


def test_expected_runes_and_focus():
    item = items()["La Bertheuze"]
    no_focus = item.runes(100)
    # Vitalité 81 à 120, niveau 81 : 100,5 × 0,2 × 81 × 0,015 + 1 = 25,42 ; Rune Vi = 5 × 0,2.
    assert no_focus["Rune Vi"] == pytest.approx(25.42, abs=0.01)
    assert item.runes(50)["Rune Vi"] == pytest.approx(no_focus["Rune Vi"] / 2)

    weights = {line.rune: line.weight(item.level) for line in item.lines}
    [(rune, count)] = item.runes(100, focus="Rune Ine").items()
    others = sum(w for r, w in weights.items() if r != "Rune Ine")
    assert rune == "Rune Ine" and count == pytest.approx(weights["Rune Ine"] + others / 2)
    assert item.focus_options() == list(no_focus)
    with pytest.raises(ValueError):
        item.runes(100, focus="Rune Fo")


def test_roll_modes():
    item = items()["La Bertheuze"]
    vi = {mode: item.runes(100, roll=mode)["Rune Vi"] for mode in ("min", "moyen", "max")}
    # Vitalité 81 à 120 : 81 × 0,2 × 81 × 0,015 + 1 = 20,68 ; 120 → 30,16.
    assert vi["min"] == pytest.approx(20.68, abs=0.01) and vi["max"] == pytest.approx(30.16, abs=0.01)
    assert vi["moyen"] == pytest.approx((vi["min"] + vi["max"]) / 2)
    assert item.runes(100, "Rune Ine", "max")["Rune Ine"] > item.runes(100, "Rune Ine", "min")["Rune Ine"]


def test_value_and_break_even():
    runes = {"Rune Fo": 10.5, "Rune Sa": 2}
    assert runes_value(runes, {"Rune Fo": 100}) == 1050  # prix manquant : 0
    assert break_even_coefficient(5_000, 10_000) == 50
    assert break_even_coefficient(5_000, 0) is None


def test_items_are_searchable_by_unique_name():
    catalog = items()
    assert len(catalog) > 3000
    assert {"Nomoon (niv. 20)", "Nomoon (niv. 28)"} <= set(catalog)
    assert all(item.lines for item in catalog.values())
