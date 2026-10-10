# Configuration PyInstaller de l'application Windows (voir scripts/build_windows.py).

import re
from pathlib import Path

import PySide6
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

ROOT = Path(SPECPATH).parent
# Moteurs d'inférence non utilisés par RapidOCR (seul onnxruntime l'est).
UNUSED = ["torch", "paddle", "openvino", "tensorrt", "MNN", "ocrmac"]

a = Analysis(
    [str(ROOT / "src" / "brisage" / "__main__.py")],
    pathex=[str(ROOT / "src")],
    # Données du jeu, icône, et modèles PP-OCRv6 téléchargés avant l'empaquetage :
    # l'application fonctionne hors ligne dès le premier lancement.
    datas=collect_data_files("brisage") + collect_data_files("rapidocr"),
    hiddenimports=collect_submodules("rapidocr", filter=lambda name: not any(u.lower() in name.lower() for u in UNUSED)),
    excludes=UNUSED,
)

# Le Python installé par uv apporte un runtime MSVC 14.36, trop ancien pour Qt 6.11 :
# QtCore.pyd ne se charge pas et l'application se ferme sans message. On embarque à la
# place le runtime livré avec PySide6, et on laisse Windows fournir son UCRT (plus récent).
RUNTIME = re.compile(r"(msvcp140(_\d|_codecvt_ids)?|vcruntime140(_1)?|concrt140|ucrtbase|api-ms-win-crt-.*)\.dll", re.I)
qt_runtime = [p for p in Path(PySide6.__file__).parent.glob("*.dll") if RUNTIME.fullmatch(p.name)]
a.binaries = [b for b in a.binaries if not RUNTIME.fullmatch(Path(b[0]).name)]
a.binaries += [(p.name, str(p), "BINARY") for p in qt_runtime]

pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Brisouf",
    console=False,
    icon=str(ROOT / "src" / "brisage" / "data" / "icon.png"),
)
coll = COLLECT(exe, a.binaries, a.datas, name="Brisouf")
