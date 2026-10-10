import pytest

from brisage.db import Database, RuneLine
from brisage.parsing import parse_purchases


@pytest.fixture
def db():
    db = Database(":memory:")
    yield db
    db.close()


PURCHASES = parse_purchases(
    "[00:04] 100 x [Corne de Boufton] (2 800 kamas)\n"
    "[00:05] 10 x [Bougie du Mineur Sombre] (14 767 kamas)"
)


def test_entry_without_result(db):
    entry_id = db.add_entry("Coiffe du Bouftou", 20, PURCHASES)
    [entry] = db.entries()
    assert entry.id == entry_id
    assert entry.cost == 17_567
    assert entry.cost_per_craft == pytest.approx(878.35)
    assert entry.kamas_obtained is None and entry.profit is None
    assert db.purchases(entry_id) == PURCHASES


def test_results_accumulate_on_entry(db):
    entry_id = db.add_entry("Coiffe du Bouftou", 20, PURCHASES)
    r1 = db.add_result([RuneLine("Rune Vi", 30, 100), RuneLine("Rune Fo", 5, 2000)])
    r2 = db.add_result([RuneLine("Rune Pa Vi", 2, 5000)])
    assert {r.id for r in db.results(unassigned_only=True)} == {r1, r2}

    db.assign_result(r1, entry_id)
    db.assign_result(r2, entry_id)
    [entry] = db.entries()
    assert entry.kamas_obtained == 3000 + 10_000 + 10_000
    assert entry.profit == 23_000 - 17_567
    assert db.results(unassigned_only=True) == []
    assert entry.coefficient is None


def test_entry_keeps_coefficient_of_assigned_results(db):
    entry_id = db.add_entry("Coiffe du Bouftou", 4, PURCHASES)
    for coefficient, count in ((90, 3), (110, 1), (None, 2), (0, 5)):
        r = db.add_result([RuneLine("Rune Vi", 1, 100)], "Coiffe du Bouftou", coefficient, count)
        db.assign_result(r, entry_id)
    db.add_result([RuneLine("Rune Vi", 1, 100)], "Coiffe du Bouftou", 300, 1)  # non attribué
    [entry] = db.entries()
    assert entry.coefficient == pytest.approx(95)  # (90×3 + 110×1) / 4
    assert (entry.coefficient_min, entry.coefficient_max) == (90, 110)


def test_delete_entry_frees_results(db):
    entry_id = db.add_entry("Coiffe du Bouftou", 1, PURCHASES)
    r = db.add_result([RuneLine("Rune Vi", 1, 100)])
    db.assign_result(r, entry_id)
    db.delete_entry(entry_id)
    assert [x.id for x in db.results(unassigned_only=True)] == [r]
