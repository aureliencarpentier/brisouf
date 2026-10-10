"""Stockage SQLite du journal de brisage."""

import os
import sqlite3
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np

from brisage.parsing import Purchase
from brisage.vision.hdv import LOT_SIZES, RuneQuote


def _data_dir() -> Path:
    """Dossier des données de l'application, à l'emplacement habituel du système."""
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "Brisage"
    if sys.platform == "win32":
        return Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming") / "Brisage"
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "Brisage"


DEFAULT_DB_PATH = _data_dir() / "brisage.db"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS journal_entries (
    id          INTEGER PRIMARY KEY,
    created_at  TEXT    NOT NULL,
    item_name   TEXT    NOT NULL,
    crafts      INTEGER NOT NULL CHECK (crafts > 0),
    cost        INTEGER NOT NULL
);

-- Détail des lignes d'achat ayant servi à calculer le coût.
CREATE TABLE IF NOT EXISTS purchases (
    id        INTEGER PRIMARY KEY,
    entry_id  INTEGER NOT NULL REFERENCES journal_entries(id) ON DELETE CASCADE,
    quantity  INTEGER NOT NULL,
    name      TEXT    NOT NULL,
    price     INTEGER NOT NULL,
    time      TEXT
);

-- Un résultat de brisage détecté ; entry_id reste NULL tant qu'il n'est pas attribué.
CREATE TABLE IF NOT EXISTS brisage_results (
    id          INTEGER PRIMARY KEY,
    created_at  TEXT NOT NULL,
    entry_id    INTEGER REFERENCES journal_entries(id) ON DELETE SET NULL
);

-- unit_price est figé au moment du brisage.
CREATE TABLE IF NOT EXISTS result_runes (
    id          INTEGER PRIMARY KEY,
    result_id   INTEGER NOT NULL REFERENCES brisage_results(id) ON DELETE CASCADE,
    rune_name   TEXT    NOT NULL,
    quantity    INTEGER NOT NULL,
    unit_price  INTEGER NOT NULL
);

-- Icônes de runes apprises (PNG), pour la reconnaissance automatique.
CREATE TABLE IF NOT EXISTS rune_templates (
    id         INTEGER PRIMARY KEY,
    rune_name  TEXT NOT NULL,
    icon       BLOB NOT NULL,
    mask       BLOB NOT NULL
);

-- Prix courant de chaque rune.
CREATE TABLE IF NOT EXISTS rune_prices (
    rune_name   TEXT PRIMARY KEY,
    price       INTEGER NOT NULL,
    updated_at  TEXT NOT NULL
);

-- Relevés de la fenêtre d'achat de l'HDV (historique), un prix par taille de lot.
CREATE TABLE IF NOT EXISTS rune_quotes (
    id           INTEGER PRIMARY KEY,
    rune_name    TEXT NOT NULL,
    captured_at  TEXT NOT NULL,
    average      INTEGER,
    lot_1        INTEGER,
    lot_10       INTEGER,
    lot_100      INTEGER,
    lot_1000     INTEGER
);
"""

# Colonnes ajoutées après la création initiale des tables.
_MIGRATIONS = {
    # « manuel » (saisi) ou « hdv » (relevé) : un changement de mode de calcul
    # ne recalcule que les prix relevés.
    "rune_prices": {
        "source": "TEXT NOT NULL DEFAULT 'manuel'",
    },
    "brisage_results": {
        "item_name": "TEXT",
        "coefficient": "INTEGER",
        "item_count": "INTEGER",
    },
}


@dataclass
class JournalEntry:
    id: int
    created_at: str
    item_name: str
    crafts: int
    cost: int
    kamas_obtained: int | None  # None tant qu'aucun résultat n'est attribué
    # Coefficient des résultats attribués : moyenne pondérée par le nombre d'objets,
    # et extrêmes lorsque les brisages en plusieurs fois n'ont pas eu le même.
    coefficient: float | None = None
    coefficient_min: int | None = None
    coefficient_max: int | None = None

    @property
    def cost_per_craft(self) -> float:
        return self.cost / self.crafts

    @property
    def profit(self) -> int | None:
        return None if self.kamas_obtained is None else self.kamas_obtained - self.cost


@dataclass
class RuneLine:
    rune_name: str
    quantity: int
    unit_price: int


@dataclass
class BrisageResult:
    id: int
    created_at: str
    entry_id: int | None
    item_name: str | None
    coefficient: int | None
    item_count: int | None
    value: int


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


class Database:
    def __init__(self, path: Path | str = DEFAULT_DB_PATH):
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(path)
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.executescript(_SCHEMA)
        self._migrate()

    def _migrate(self) -> None:
        for table, columns in _MIGRATIONS.items():
            existing = {row[1] for row in self.conn.execute(f"PRAGMA table_info({table})")}
            for name, sql_type in columns.items():
                if name not in existing:
                    self.conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {sql_type}")
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()

    # --- Journal -----------------------------------------------------------

    def add_entry(self, item_name: str, crafts: int, purchases: list[Purchase]) -> int:
        cost = sum(p.price for p in purchases)
        with self.conn:
            cur = self.conn.execute(
                "INSERT INTO journal_entries (created_at, item_name, crafts, cost) VALUES (?, ?, ?, ?)",
                (_now(), item_name, crafts, cost),
            )
            entry_id = cur.lastrowid
            self.conn.executemany(
                "INSERT INTO purchases (entry_id, quantity, name, price, time) VALUES (?, ?, ?, ?, ?)",
                [(entry_id, p.quantity, p.name, p.price, p.time) for p in purchases],
            )
        return entry_id

    def delete_entry(self, entry_id: int) -> None:
        with self.conn:
            self.conn.execute("DELETE FROM journal_entries WHERE id = ?", (entry_id,))

    def entries(self) -> list[JournalEntry]:
        rows = self.conn.execute(
            """
            SELECT e.id, e.created_at, e.item_name, e.crafts, e.cost,
                   (SELECT SUM(rr.quantity * rr.unit_price)
                      FROM brisage_results r JOIN result_runes rr ON rr.result_id = r.id
                     WHERE r.entry_id = e.id),
                   c.average, c.low, c.high
              FROM journal_entries e
              LEFT JOIN (
                    SELECT entry_id,
                           1.0 * SUM(coefficient * COALESCE(item_count, 1))
                               / SUM(COALESCE(item_count, 1)) AS average,
                           MIN(coefficient) AS low, MAX(coefficient) AS high
                      FROM brisage_results
                     -- 0 : coefficient non lu, enregistré ainsi par les anciennes versions.
                     WHERE entry_id IS NOT NULL AND coefficient > 0
                     GROUP BY entry_id
                   ) c ON c.entry_id = e.id
             ORDER BY e.id DESC
            """
        )
        return [JournalEntry(*row) for row in rows]

    def purchases(self, entry_id: int) -> list[Purchase]:
        rows = self.conn.execute(
            "SELECT quantity, name, price, time FROM purchases WHERE entry_id = ? ORDER BY id",
            (entry_id,),
        )
        return [Purchase(*row) for row in rows]

    def last_cost_per_craft(self, item_name: str) -> float | None:
        """Coût par craft de la dernière ligne du journal pour cet objet."""
        row = self.conn.execute(
            "SELECT 1.0 * cost / crafts FROM journal_entries WHERE item_name = ? COLLATE NOCASE"
            " ORDER BY id DESC LIMIT 1",
            (item_name,),
        ).fetchone()
        return row and row[0]

    def last_coefficient(self, item_name: str) -> int | None:
        """Coefficient du dernier brisage enregistré de cet objet."""
        row = self.conn.execute(
            "SELECT coefficient FROM brisage_results"
            " WHERE item_name = ? COLLATE NOCASE AND coefficient > 0 ORDER BY id DESC LIMIT 1",
            (item_name,),
        ).fetchone()
        return row and row[0]

    def item_names(self) -> list[str]:
        rows = self.conn.execute("SELECT DISTINCT item_name FROM journal_entries ORDER BY item_name")
        return [r[0] for r in rows]

    # --- Résultats de brisage ------------------------------------------------

    def add_result(
        self,
        runes: list[RuneLine],
        item_name: str | None = None,
        coefficient: int | None = None,
        item_count: int | None = None,
    ) -> int:
        with self.conn:
            cur = self.conn.execute(
                "INSERT INTO brisage_results (created_at, item_name, coefficient, item_count)"
                " VALUES (?, ?, ?, ?)",
                (_now(), item_name, coefficient, item_count),
            )
            result_id = cur.lastrowid
            self.conn.executemany(
                "INSERT INTO result_runes (result_id, rune_name, quantity, unit_price) VALUES (?, ?, ?, ?)",
                [(result_id, r.rune_name, r.quantity, r.unit_price) for r in runes],
            )
        return result_id

    def assign_result(self, result_id: int, entry_id: int | None) -> None:
        with self.conn:
            self.conn.execute(
                "UPDATE brisage_results SET entry_id = ? WHERE id = ?", (entry_id, result_id)
            )

    def delete_result(self, result_id: int) -> None:
        with self.conn:
            self.conn.execute("DELETE FROM brisage_results WHERE id = ?", (result_id,))

    def results(self, unassigned_only: bool = False) -> list[BrisageResult]:
        where = "WHERE r.entry_id IS NULL" if unassigned_only else ""
        rows = self.conn.execute(
            f"""
            SELECT r.id, r.created_at, r.entry_id, r.item_name, r.coefficient, r.item_count,
                   COALESCE(SUM(rr.quantity * rr.unit_price), 0)
              FROM brisage_results r LEFT JOIN result_runes rr ON rr.result_id = r.id
              {where}
             GROUP BY r.id
             ORDER BY r.id DESC
            """
        )
        return [BrisageResult(*row) for row in rows]

    def result_runes(self, result_id: int) -> list[RuneLine]:
        rows = self.conn.execute(
            "SELECT rune_name, quantity, unit_price FROM result_runes WHERE result_id = ? ORDER BY id",
            (result_id,),
        )
        return [RuneLine(*row) for row in rows]

    # --- Icônes et prix des runes ---------------------------------------------

    def add_rune_template(self, rune_name: str, icon: np.ndarray, mask: np.ndarray) -> None:
        icon_png = cv2.imencode(".png", icon)[1].tobytes()
        mask_png = cv2.imencode(".png", mask.astype(np.uint8) * 255)[1].tobytes()
        with self.conn:
            self.conn.execute(
                "INSERT INTO rune_templates (rune_name, icon, mask) VALUES (?, ?, ?)",
                (rune_name, icon_png, mask_png),
            )

    def rune_templates(self) -> list[tuple[str, np.ndarray, np.ndarray]]:
        rows = self.conn.execute("SELECT rune_name, icon, mask FROM rune_templates ORDER BY id")
        decode = lambda blob, flag: cv2.imdecode(np.frombuffer(blob, np.uint8), flag)
        return [
            (name, decode(icon, cv2.IMREAD_COLOR), decode(mask, cv2.IMREAD_GRAYSCALE) > 0)
            for name, icon, mask in rows
        ]

    def set_rune_price(self, rune_name: str, price: int, source: str = "manuel") -> None:
        with self.conn:
            self.conn.execute(
                "INSERT INTO rune_prices (rune_name, price, updated_at, source) VALUES (?, ?, ?, ?)"
                " ON CONFLICT(rune_name) DO UPDATE SET"
                " price = excluded.price, updated_at = excluded.updated_at, source = excluded.source",
                (rune_name, price, _now(), source),
            )

    def rune_prices(self) -> dict[str, tuple[int, str]]:
        """Nom de rune → (prix, date de mise à jour)."""
        rows = self.conn.execute("SELECT rune_name, price, updated_at FROM rune_prices")
        return {name: (price, updated_at) for name, price, updated_at in rows}

    def rune_price_sources(self) -> dict[str, str]:
        """Nom de rune → « manuel » ou « hdv »."""
        return dict(self.conn.execute("SELECT rune_name, source FROM rune_prices"))

    def add_rune_quote(self, rune_name: str, quote: RuneQuote) -> None:
        with self.conn:
            self.conn.execute(
                "INSERT INTO rune_quotes (rune_name, captured_at, average, lot_1, lot_10, lot_100, lot_1000)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                (rune_name, _now(), quote.average, *(quote.lots.get(size) for size in LOT_SIZES)),
            )

    def latest_rune_quotes(self) -> dict[str, RuneQuote]:
        """Dernier relevé HDV de chaque rune."""
        rows = self.conn.execute(
            """
            SELECT rune_name, average, lot_1, lot_10, lot_100, lot_1000
              FROM rune_quotes q
             WHERE id = (SELECT MAX(id) FROM rune_quotes WHERE rune_name = q.rune_name)
            """
        )
        quotes = {}
        for name, average, *lots in rows:
            sizes = {size: price for size, price in zip(LOT_SIZES, lots) if price is not None}
            quotes[name] = RuneQuote(name, average, sizes)
        return quotes
