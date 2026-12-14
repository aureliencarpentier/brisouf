"""Génère les référentiels embarqués depuis un export validé de dofusdb-fetcher."""

import argparse
from collections import Counter
from datetime import datetime, timedelta
import hashlib
import json
from pathlib import Path
import re
import shutil
import sys
from urllib.parse import urlsplit

DATA_DIR = Path(__file__).parents[1] / "src" / "brisage" / "data"
EQUIPMENT_SUPER_TYPES = {
    "Amulette", "Arme", "Anneau", "Ceinture", "Bottes", "Bouclier",
    "Chapeau", "Cape", "Familier", "Dofus / Trophée / Prysmaradite",
}
RUNE_TYPE_ID = 78


def read_collection(export: Path, name: str, collections: dict) -> list[dict]:
    metadata = collections.get(name)
    if not isinstance(metadata, dict):
        raise ValueError(f"Collection obligatoire absente ou invalide : {name}")
    if metadata.get("filters") != {}:
        raise ValueError(f"La collection {name} doit être complète (filters doit valoir {{}}).")

    filename = metadata.get("file")
    if filename != f"{name}.json" or metadata.get("endpoint") != f"/{name}":
        raise ValueError(f"Fichier ou endpoint incohérent pour la collection {name}.")
    path = export / filename
    raw = path.read_bytes()
    size = metadata.get("size_bytes")
    if type(size) is not int or len(raw) != size or hashlib.sha256(raw).hexdigest() != metadata.get("sha256"):
        raise ValueError(f"Taille ou empreinte SHA-256 incohérente : {path}")

    try:
        records = json.loads(raw.decode("utf-8"))
    except ValueError as exc:
        raise ValueError(f"JSON invalide dans {path} : {exc}") from exc
    count = metadata.get("count")
    if not isinstance(records, list) or type(count) is not int or len(records) != count:
        raise ValueError(f"Tableau ou compteur incohérent : {path}")
    ids = set()
    for record in records:
        if not isinstance(record, dict) or type(record.get("id")) is not int or record["id"] in ids:
            raise ValueError(f"Enregistrement ou identifiant invalide ou dupliqué : {path}")
        ids.add(record["id"])
    return records


def read_export(export: Path) -> tuple[str, list[dict], list[dict]]:
    # La CLI valide l'export complet. On revérifie les octets consommés ici.
    path = export / "manifest.json"
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise ValueError(f"Manifeste invalide ({path}) : {exc}") from exc
    if not isinstance(manifest, dict):
        raise ValueError(f"Manifeste invalide : {path}")
    schema = manifest.get("schema_version")
    if type(schema) is not int or schema != 1:
        raise ValueError(f"schema_version incompatible : {schema!r} (attendu : 1).")
    version = manifest.get("game_version")
    if not isinstance(version, str) or not version.strip():
        raise ValueError("game_version absente ou invalide dans le manifeste.")
    generator = manifest.get("generator")
    if not isinstance(generator, dict) or generator.get("name") != "dofusdb-fetcher":
        raise ValueError("Générateur invalide dans le manifeste.")
    generator_version = generator.get("version")
    if not isinstance(generator_version, str) or not generator_version.strip():
        raise ValueError("Version du générateur absente ou invalide dans le manifeste.")
    source = manifest.get("source")
    if not isinstance(source, dict) or source.get("name") != "dofusdb":
        raise ValueError("Source invalide dans le manifeste.")
    base_url = source.get("base_url")
    url = urlsplit(base_url) if isinstance(base_url, str) else None
    if url is None or url.scheme not in {"https", "http"} or not url.hostname:
        raise ValueError("Adresse de la source invalide dans le manifeste.")
    fetched_at = manifest.get("fetched_at")
    try:
        timestamp = datetime.fromisoformat(fetched_at)
    except (TypeError, ValueError) as exc:
        raise ValueError("Date d'acquisition invalide dans le manifeste.") from exc
    if timestamp.utcoffset() != timedelta(0) or type(manifest.get("pretty", False)) is not bool:
        raise ValueError("Date UTC ou champ pretty invalide dans le manifeste.")
    collections = manifest.get("collections")
    if not isinstance(collections, dict):
        raise ValueError("Table collections absente ou invalide dans le manifeste.")
    return version, read_collection(export, "items", collections), read_collection(export, "effects", collections)


def french_text(record: object, key: str) -> str | None:
    translations = record.get(key) if isinstance(record, dict) else None
    text = translations.get("fr") if isinstance(translations, dict) else None
    return text if isinstance(text, str) and text.strip() else None


def select_equipment(items: list[dict]) -> list[dict]:
    equipment = []
    for item in items:
        item_type = item.get("type")
        if not isinstance(item_type, dict):
            continue
        if french_text(item_type.get("superType"), "name") not in EQUIPMENT_SUPER_TYPES:
            continue
        name = french_text(item, "name")
        type_name = french_text(item_type, "name")
        if name is not None and type_name is not None:
            equipment.append({
                "name": name, "level": item["level"], "type": type_name, "effects": item.get("effects") or [],
            })
    return equipment


def select_runes(items: list[dict]) -> list[dict]:
    return [item for item in items if item.get("typeId") == RUNE_TYPE_ID]


def effect_label(description: str) -> str:
    """« #1{{~1~2 à }}#2% Résistance Feu » → « % Résistance Feu »."""
    label = re.sub(r"#\d|\{\{[^}]*\}\}", "", description)
    return " ".join(label.split())


def build_rune_effects(runes: list[dict], effects: list[dict]) -> dict[str, dict]:
    definitions = {effect["id"]: effect for effect in effects}
    # À quantité égale, conserver la première rune comme dans l'ancien import.
    base_runes: dict[int, tuple[str, int]] = {}
    for rune in runes:
        name = french_text(rune, "name")
        if name is None:
            continue
        for effect in rune.get("effects") or []:
            effect_id, amount = effect["effectId"], effect["from"]
            if amount > 0 and (effect_id not in base_runes or amount < base_runes[effect_id][1]):
                base_runes[effect_id] = (name, amount)

    result = {}
    for effect_id, (rune, amount) in sorted(base_runes.items()):
        definition = definitions.get(effect_id)
        description = french_text(definition, "description")
        if description is not None:
            result[str(effect_id)] = {
                "label": effect_label(description),
                "rune": rune,
                "amount": amount,
                "power": round(definition["effectPowerRate"], 4),
            }
    return result


def transform_equipment(equipment: list[dict], rune_effects: dict[str, dict]) -> list[dict]:
    items = []
    for item in equipment:
        lines = [
            [e["effectId"], e["from"], max(e["from"], e["to"])]
            for e in item["effects"]
            if str(e["effectId"]) in rune_effects and e["from"] > 0
        ]
        if lines:
            items.append({**item, "effects": lines})
    return items


def deduplicate_and_name(items: list[dict]) -> list[dict]:
    # Distinguer les homonymes par le niveau, puis numéroter les variantes restantes.
    unique = {json.dumps(item, sort_keys=True): item.copy() for item in items}
    items = sorted(unique.values(), key=lambda i: (i["name"], i["level"], i["effects"]))
    for suffix in (lambda i, n: f" (niv. {i['level']})", lambda i, n: f" (variante {n})"):
        counts = Counter(item["name"] for item in items)
        seen = Counter()
        for item in items:
            name = item["name"]
            if counts[name] > 1:
                seen[name] += 1
                item["name"] += suffix(item, seen[name])
    if len({item["name"] for item in items}) != len(items):
        raise ValueError("Des noms d'équipements se confondent après le nommage des variantes.")
    return items


def write_outputs(data_dir: Path, outputs: dict[str, str]) -> None:
    # Même volume pour les remplacements atomiques, et un seul import à la fois.
    staging = data_dir / ".import-items"
    try:
        staging.mkdir()
    except FileExistsError as exc:
        raise ValueError(f"Import en cours ou interrompu, vérifier {staging}.") from exc

    backups = staging / "previous"
    published = []
    keep_backups = False
    try:
        backups.mkdir()
        for name, content in outputs.items():
            (staging / name).write_bytes(content.encode("utf-8"))
            target = data_dir / name
            if target.exists():
                shutil.copy2(target, backups / name)
        try:
            for name in outputs:
                (staging / name).replace(data_dir / name)
                published.append(name)
        except (OSError, KeyboardInterrupt):
            keep_backups = True
            try:
                for name in reversed(published):
                    backup = backups / name
                    if backup.exists():
                        backup.replace(data_dir / name)
                    else:
                        (data_dir / name).unlink()
            except OSError as exc:
                raise OSError(f"Restauration incomplète. Vérifier les sauvegardes dans {backups} : {exc}") from exc
            keep_backups = False
            raise
    finally:
        if not keep_backups:
            shutil.rmtree(staging)


def import_items(export: Path, data_dir: Path) -> None:
    version, raw_items, effects = read_export(export)
    runes = select_runes(raw_items)
    rune_names = sorted({name for rune in runes if (name := french_text(rune, "name")) is not None})
    rune_effects = build_rune_effects(runes, effects)
    items = deduplicate_and_name(transform_equipment(select_equipment(raw_items), rune_effects))
    if not items or not rune_effects or not rune_names:
        raise ValueError("Export incomplet : aucun équipement, aucun effet exploitable ou aucune rune.")

    previous_runes = data_dir / "runes.json"
    if previous_runes.exists():
        previous_names = set(json.loads(previous_runes.read_text(encoding="utf-8")))
        for label, names in (
            ("Runes ajoutées", set(rune_names) - previous_names),
            ("Runes retirées", previous_names - set(rune_names)),
        ):
            if names:
                print(f"{label} : {', '.join(sorted(names))}", file=sys.stderr)

    write_outputs(data_dir, {
        "rune_effects.json": json.dumps(rune_effects, ensure_ascii=False, indent=1, allow_nan=False),
        "runes.json": json.dumps(rune_names, ensure_ascii=False, indent=0),
        "items.json": json.dumps(
            {"game_version": version, "items": items}, ensure_ascii=False, separators=(",", ":"), allow_nan=False,
        ),
    })
    print(f"{len(items)} objets, {len(rune_effects)} effets donnant une rune, {len(rune_names)} runes (jeu {version}).")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--export", type=Path, required=True, help="Répertoire de l'export validé.")
    args = parser.parse_args()
    try:
        import_items(args.export, DATA_DIR)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.exit(1, f"Import impossible : {exc}\n")


if __name__ == "__main__":
    main()
