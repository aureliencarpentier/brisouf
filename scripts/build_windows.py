"""Construit l'application Windows dans E:\\Documents\\Brisouf (Brisouf.exe et ses fichiers).

Se lance depuis WSL ou depuis Windows ; uv doit être installé côté Windows.
Depuis WSL, le projet est copié sur le disque Windows et construit par le uv de Windows :
PyInstaller ne produit un .exe que s'il tourne lui-même sous Windows.

Usage :
    uv run scripts/build_windows.py
"""

import os
import shutil
import subprocess
import sys
from pathlib import Path, PureWindowsPath

ROOT = Path(__file__).parents[1]
DIST = PureWindowsPath(r"E:\Documents")
APP = "Brisouf"


def windows_env(name: str) -> str:
    if sys.platform == "win32":
        return os.environ[name]
    out = subprocess.run(["cmd.exe", "/c", f"echo %{name}%"], cwd="/mnt/c", capture_output=True, text=True, check=True)
    return out.stdout.strip()


def local_path(path: PureWindowsPath) -> Path:
    """Chemin Windows vu depuis ce système (/mnt/c/... sous WSL)."""
    if sys.platform == "win32":
        return Path(path)
    return Path(subprocess.run(["wslpath", "-u", str(path)], capture_output=True, text=True, check=True).stdout.strip())


def find_uv() -> Path:
    if sys.platform == "win32" and (uv := shutil.which("uv")):
        return Path(uv)
    profile = PureWindowsPath(windows_env("USERPROFILE"))
    local = PureWindowsPath(windows_env("LOCALAPPDATA"))
    for candidate in (profile / ".local" / "bin" / "uv.exe", local / "Microsoft" / "WinGet" / "Links" / "uv.exe"):
        if local_path(candidate).exists():
            return local_path(candidate)
    sys.exit("uv est introuvable côté Windows : installe-le (voir le README), puis relance.")


def copy_sources(build: Path) -> None:
    """Copie les fichiers du projet (suivis ou non, hors .gitignore), tels qu'ils sont sur le disque."""
    files = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"],
        cwd=ROOT, capture_output=True, text=True, check=True,
    ).stdout.split("\0")
    for name in ("src", "scripts", "tests"):
        shutil.rmtree(build / name, ignore_errors=True)
    for name in filter(None, files):
        source = ROOT / name
        if source.is_file():
            (build / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, build / name)


def main() -> None:
    target = local_path(DIST / APP)
    # PyInstaller remplace tout le dossier : on ne touche qu'à une construction précédente.
    if target.exists() and not (target / f"{APP}.exe").exists():
        sys.exit(f"{DIST / APP} existe et ne contient pas {APP}.exe : rien n'est écrasé.")

    build_win = PureWindowsPath(windows_env("LOCALAPPDATA")) / APP / "build"
    build = local_path(build_win)
    build.mkdir(parents=True, exist_ok=True)
    print(f"Copie du projet vers {build_win}")
    copy_sources(build)

    uv = str(find_uv())
    # Sous Windows, ne pas hériter de l'environnement virtuel du projet d'origine.
    env = {k: v for k, v in os.environ.items() if k != "VIRTUAL_ENV"}

    def run(*args: str) -> None:
        subprocess.run([uv, *args], cwd=build, env=env, check=True)

    run("sync", "--frozen")
    # Télécharge les modèles d'OCR dans l'environnement, pour les inclure dans l'application.
    run("run", "--frozen", "python", "-c", "from brisage.ocr import _rapidocr_engine; _rapidocr_engine()")
    run(
        "run", "--frozen", "--with", "pyinstaller", "pyinstaller", "--noconfirm",
        "--distpath", str(DIST), "--workpath", str(build_win / "pyinstaller"),
        str(build_win / "scripts" / "brisouf.spec"),
    )
    print(f"\nApplication prête : {DIST / APP / (APP + '.exe')}")


if __name__ == "__main__":
    main()
