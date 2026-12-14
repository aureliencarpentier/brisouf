import hashlib
import json
from pathlib import Path

import pytest

from scripts import import_items as importer


def effect(effect_id=118, low=1, high=0):
    return {"effectId": effect_id, "from": low, "to": high}


def equipment(item_id, name="Amulette d’épreuve", level=10, effects=None, super_type="Amulette"):
    return {
        "id": item_id,
        "typeId": 1,
        "name": {"fr": name},
        "level": level,
        "type": {"name": {"fr": "Amulette"}, "superType": {"name": {"fr": super_type}}},
        "effects": [effect()] if effects is None else effects,
    }


def rune(item_id, name, *effects):
    return {"id": item_id, "typeId": 78, "name": {"fr": name}, "effects": list(effects)}


def write_collection(export, name, records, filters=None):
    raw = json.dumps(records, ensure_ascii=False).encode("utf-8")
    filename = f"{name}.json"
    (export / filename).write_bytes(raw)
    return {
        "file": filename, "endpoint": f"/{name}", "filters": {} if filters is None else filters,
        "count": len(records), "size_bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest(),
    }


@pytest.fixture
def dataset(tmp_path):
    export = tmp_path / "export"
    export.mkdir()
    out = tmp_path / "data"
    out.mkdir()
    items = [
        equipment(1, effects=[effect(low=2, high=4), effect(low=5, high=2), effect(low=0), effect(999)]),
        equipment(2, super_type="Ressource"),
        {**equipment(3), "typeId": 264, "type": None},
        {**equipment(4), "type": {"name": {"fr": "Amulette"}}},
        {**equipment(5), "name": {"en": "Untranslated"}},
        equipment(6, effects=[effect(999), effect(119), effect(low=-2)]),
        {**equipment(7, effects=[]), "possibleEffects": [effect()]},
        equipment(8, super_type=None),
        {**equipment(9), "type": {"superType": {"name": {"fr": "Amulette"}}}},
        rune(40, "Rune Ra Fo", effect(low=10)),
        rune(41, "Rune Pa Fo", effect(low=3)),
        rune(42, "Rune Fo", effect(), effect(999), effect(119)),
        rune(43, "Rune sans effet positif", effect(low=0), effect(low=-1)),
        {**rune(44, "Unused", effect()), "name": {"en": "Untranslated"}},
        rune(45, "Rune Épreuve", effect(low=1)),
    ]
    effects = [
        {"id": 118, "description": {"fr": "#1{{~1~2 à }}#2  Force"}, "effectPowerRate": 1.23456},
        {"id": 119, "description": {"en": "Untranslated"}, "effectPowerRate": 1},
    ]
    manifest = {
        "schema_version": 1,
        "generator": {"name": "dofusdb-fetcher", "version": "0.2.0"},
        "source": {"name": "dofusdb", "base_url": "https://api.dofusdb.fr"},
        "fetched_at": "2026-12-14T20:49:29.361Z",
        "game_version": "3.8.4.8",
        "collections": {
            "items": write_collection(export, "items", items),
            "effects": write_collection(export, "effects", effects),
            "recipes": write_collection(export, "recipes", [{"resultId": 1}]),
        },
    }
    write_manifest(export, manifest)
    return export, out, manifest


def write_manifest(export, manifest):
    (export / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")


def snapshot(out):
    return {path.name: path.read_bytes() for path in out.iterdir()}


def test_import_rules_and_repeatability(dataset, capsys):
    export, out, _ = dataset
    (out / "runes.json").write_text('["Rune Fo", "Rune Ancienne"]', encoding="utf-8")
    importer.import_items(export, out)
    first = snapshot(out)
    assert json.loads(first["items.json"]) == {
        "game_version": "3.8.4.8",
        "items": [{"name": "Amulette d’épreuve", "level": 10, "type": "Amulette",
                   "effects": [[118, 2, 4], [118, 5, 5]]}],
    }
    assert json.loads(first["rune_effects.json"]) == {
        "118": {"label": "Force", "rune": "Rune Fo", "amount": 1, "power": 1.2346},
    }
    assert json.loads(first["runes.json"]) == ["Rune Fo", "Rune Pa Fo", "Rune Ra Fo", "Rune sans effet positif", "Rune Épreuve"]
    assert "Runes retirées : Rune Ancienne" in capsys.readouterr().err
    importer.import_items(export, out)
    assert snapshot(out) == first
    assert not capsys.readouterr().err


@pytest.mark.parametrize(("problem", "message"), [
    ("missing_manifest", "manifest.json"),
    ("invalid_manifest", "Manifeste invalide"),
    ("schema", "schema_version incompatible"),
    ("version", "game_version absente"),
    ("generator", "Générateur invalide"),
    ("date", "Date d'acquisition invalide"),
    ("missing_effects", "Collection obligatoire absente"),
    ("filtered_runes", "collection items doit être complète"),
    ("runes_only", "Export incomplet"),
    ("filtered_effects", "collection effects doit être complète"),
    ("filename", "Fichier ou endpoint incohérent"),
    ("missing_file", "effects.json"),
    ("hash", "SHA-256 incohérente"),
    ("size", "SHA-256 incohérente"),
    ("count", "compteur incohérent"),
    ("duplicate_ids", "identifiant invalide ou dupliqué"),
])
def test_bad_exports_preserve_data(dataset, problem, message):
    export, out, manifest = dataset
    collections = manifest["collections"]
    match problem:
        case "schema":
            manifest["schema_version"] = 2
        case "version":
            del manifest["game_version"]
        case "generator":
            del manifest["generator"]
        case "date":
            manifest["fetched_at"] = "inconnue"
        case "missing_effects":
            del collections["effects"]
        case "filtered_runes" | "runes_only":
            filters = {"typeId": ["78"]} if problem == "filtered_runes" else {}
            collections["items"] = write_collection(export, "items", [rune(1, "Rune Fo", effect())], filters)
        case "filtered_effects":
            collections["effects"]["filters"] = {"id": ["118"]}
        case "filename":
            collections["effects"]["file"] = "../effects.json"
        case "missing_file":
            (export / "effects.json").unlink()
        case "hash":
            collections["effects"]["sha256"] = "0" * 64
        case "size":
            collections["effects"]["size_bytes"] += 1
        case "count":
            collections["effects"]["count"] += 1
        case "duplicate_ids":
            collections["items"] = write_collection(export, "items", [equipment(1), equipment(1)])
    write_manifest(export, manifest)
    match problem:
        case "missing_manifest":
            (export / "manifest.json").unlink()
        case "invalid_manifest":
            (export / "manifest.json").write_bytes(b"{")

    for name in ("items.json", "rune_effects.json", "runes.json"):
        (out / name).write_bytes(b"[]")
    before = snapshot(out)
    with pytest.raises((ValueError, FileNotFoundError), match=message):
        importer.import_items(export, out)
    assert snapshot(out) == before


def test_duplicate_and_homonym_conventions():
    raw = [
        equipment(1, level=30),
        equipment(2),
        equipment(3, effects=[effect(low=2)]),
        equipment(4),
    ]
    items = importer.transform_equipment(importer.select_equipment(raw), {"118": {}})
    result = importer.deduplicate_and_name(items)
    assert [(item["name"], item["effects"][0][1]) for item in result] == [
        ("Amulette d’épreuve (niv. 10) (variante 1)", 1),
        ("Amulette d’épreuve (niv. 10) (variante 2)", 2),
        ("Amulette d’épreuve (niv. 30)", 1),
    ]


def test_publication_rolls_back_after_replacement_error(dataset, monkeypatch):
    export, out, _ = dataset
    (out / "runes.json").write_bytes(b"[]")
    (out / "items.json").write_bytes(b"{}")
    before = snapshot(out)
    replace = Path.replace

    def fail_on_last_file(source, destination):
        if source.parent == out / ".import-items" and source.name == "items.json":
            raise PermissionError("échec de publication simulé")
        return replace(source, destination)

    monkeypatch.setattr(Path, "replace", fail_on_last_file)
    with pytest.raises(PermissionError, match="échec de publication simulé"):
        importer.import_items(export, out)
    assert snapshot(out) == before
