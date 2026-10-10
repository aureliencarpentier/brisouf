"""Signaux sonores : un retour pendant la surveillance, sans quitter le jeu des yeux."""

import subprocess
import sys
from pathlib import Path

SUCCESS = "Glass"
ERROR = "Basso"
_SOUNDS = Path("/System/Library/Sounds")


def play(name: str) -> None:
    """Joue un son système de macOS sans bloquer l'interface (silencieux ailleurs)."""
    path = _SOUNDS / f"{name}.aiff"
    if sys.platform == "darwin" and path.exists():
        subprocess.Popen(["afplay", str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
