"""Signaux sonores : un retour pendant la surveillance, sans quitter le jeu des yeux."""

import subprocess
import sys
from pathlib import Path

SUCCESS = "success"
ERROR = "error"

# Sons système courts et discrets.
_SOUNDS = {
    "darwin": {SUCCESS: "/System/Library/Sounds/Glass.aiff", ERROR: "/System/Library/Sounds/Basso.aiff"},
    # Clic de l'explorateur (0,06 s) et ancien « ding » (0,4 s), parmi les plus doux de Windows.
    "win32": {SUCCESS: r"C:\Windows\Media\Windows Navigation Start.wav", ERROR: r"C:\Windows\Media\ding.wav"},
}


def play(name: str) -> None:
    """Joue un son système sans bloquer l'interface (silencieux sur les autres systèmes)."""
    path = _SOUNDS.get(sys.platform, {}).get(name)
    if path is None or not Path(path).exists():
        return
    if sys.platform == "darwin":
        subprocess.Popen(["afplay", path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    else:
        import winsound

        winsound.PlaySound(path, winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
