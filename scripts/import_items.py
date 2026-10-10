"""Génère les données du brisage théorique (src/brisage/data/) :

- items.json        : équipements (nom, niveau, type, effets), depuis ../dofus-stuffer
- rune_effects.json : pour chaque effet, la rune de base obtenue au brisage et son poids

Les objets viennent du jeu de données de dofus-stuffer (issu de DofusDB) ; la liste
des runes et l'effet qu'elles apportent viennent de l'API DofusDB.

Usage :
    uv run python scripts/import_items.py [--stuffer ../dofus-stuffer]
"""

import argparse
import json
import re
import urllib.request
from pathlib import Path

DATA_DIR = Path(__file__).parents[1] / "src" / "brisage" / "data"
RUNES_URL = "https://api.dofusdb.fr/items?typeId=78&$limit=50&$skip={skip}"


def fetch_runes() -> list[dict]:
    runes, skip = [], 0
    while True:
        request = urllib.request.Request(RUNES_URL.format(skip=skip), headers={"Accept": "application/json"})
        with urllib.request.urlopen(request, timeout=20) as response:
            page = json.load(response)
        runes += page["data"]
        skip += len(page["data"])
        if not page["data"] or skip >= page["total"]:
            return runes


def effect_label(description: str) -> str:
    """« #1{{~1~2 à }}#2% Résistance Feu » → « % Résistance Feu »."""
    label = re.sub(r"#\d|\{\{[^}]*\}\}", "", description)
    return " ".join(label.split())


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--stuffer", type=Path, default=Path(__file__).parents[2] / "dofus-stuffer")
    raw = parser.parse_args().stuffer / "data" / "raw"

    effects = {e["id"]: e for e in json.loads((raw / "effects.json").read_text())}

    # Rune de base d'un effet : celle qui apporte le moins de points (Rune Fo, pas Pa ni Ra).
    base_runes: dict[int, tuple[str, int]] = {}
    for rune in fetch_runes():
        for e in rune.get("effects", []):
            amount = e["from"]
            if amount > 0 and (e["effectId"] not in base_runes or amount < base_runes[e["effectId"]][1]):
                base_runes[e["effectId"]] = (rune["name"]["fr"], amount)

    rune_effects = {
        str(effect_id): {
            "label": effect_label(effects[effect_id]["description"]["fr"]),
            "rune": rune,
            "amount": amount,
            "power": round(effects[effect_id]["effectPowerRate"], 4),
        }
        for effect_id, (rune, amount) in sorted(base_runes.items())
        if effect_id in effects
    }

    items = []
    for item in json.loads((raw / "items.json").read_text()):
        lines = [
            [e["effectId"], e["from"], max(e["from"], e["to"])]
            for e in item["effects"]
            if str(e["effectId"]) in rune_effects and e["from"] > 0
        ]
        if lines:
            items.append(
                {"name": item["name"]["fr"], "level": item["level"], "type": item["typeName"]["fr"], "effects": lines}
            )

    # Quelques objets portent le même nom : on garde un exemplaire des copies identiques
    # et on distingue les variantes par le niveau, puis par un numéro.
    unique = {json.dumps(i, sort_keys=True): i for i in items}
    items = sorted(unique.values(), key=lambda i: (i["name"], i["level"], i["effects"]))
    for suffix in (lambda i, n: f" (niv. {i['level']})", lambda i, n: f" (variante {n})"):
        names = [i["name"] for i in items]
        seen: dict[str, int] = {}
        for item in items:
            if names.count(item["name"]) > 1:
                seen[item["name"]] = seen.get(item["name"], 0) + 1
                item["name"] += suffix(item, seen[item["name"]])

    meta = json.loads((raw / "meta.json").read_text())
    (DATA_DIR / "items.json").write_text(
        json.dumps({"game_version": meta.get("game_version"), "items": items}, ensure_ascii=False, separators=(",", ":"))
    )
    (DATA_DIR / "rune_effects.json").write_text(json.dumps(rune_effects, ensure_ascii=False, indent=1))
    print(f"{len(items)} objets, {len(rune_effects)} effets donnant une rune (jeu {meta.get('game_version')}).")


if __name__ == "__main__":
    main()
