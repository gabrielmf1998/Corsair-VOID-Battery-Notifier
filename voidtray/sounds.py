"""
Sons de alerta. Usa QtMultimedia (em processo) e cai para um tocador de linha
de comando se o Qt não der conta do formato.

Os arquivos vêm dos temas já instalados no sistema — nada é embutido nem
baixado.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

_OCEAN = Path("/usr/share/sounds/ocean/stereo")
_FDO = Path("/usr/share/sounds/freedesktop/stereo")

# rótulo -> caminho candidato (só entram os que existem na máquina)
_CANDIDATES = [
    ("Battery caution (KDE)", _OCEAN / "battery-caution.oga"),
    ("Battery low (KDE)",     _OCEAN / "battery-low.oga"),
    ("Battery full (KDE)",    _OCEAN / "battery-full.oga"),
    ("Alarm clock",           _FDO / "alarm-clock-elapsed.oga"),
    ("Warning",               _FDO / "dialog-warning.oga"),
    ("Bell",                  _FDO / "bell.oga"),
    ("Complete",              _FDO / "complete.oga"),
    ("Information",           _FDO / "dialog-information.oga"),
    ("Device added",          _FDO / "device-added.oga"),
    ("Device removed",        _FDO / "device-removed.oga"),
]


def catalog() -> list[tuple[str, str]]:
    """[(rótulo, caminho)] com os sons realmente presentes, mais 'Silent'."""
    found = [(label, str(path)) for label, path in _CANDIDATES if path.is_file()]
    return [("Silent", "")] + found


def default_for(kind: str) -> str:
    """Escolha inicial sensata para 'critical' e 'full'."""
    order = {
        "critical": ["battery-caution.oga", "dialog-warning.oga", "bell.oga"],
        "full": ["battery-full.oga", "complete.oga", "dialog-information.oga"],
    }.get(kind, [])
    available = {Path(p).name: p for _, p in catalog() if p}
    for name in order:
        if name in available:
            return available[name]
    return ""


class Player:
    """Mantém o QMediaPlayer vivo — sem isso o GC corta o áudio no meio."""

    def __init__(self) -> None:
        self._player = None
        self._output = None
        try:
            from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
            self._output = QAudioOutput()
            self._output.setVolume(0.85)
            self._player = QMediaPlayer()
            self._player.setAudioOutput(self._output)
        except Exception:
            self._player = None

    def play(self, path: str) -> None:
        if not path or not Path(path).is_file():
            return
        if self._player is not None:
            try:
                from PySide6.QtCore import QUrl
                self._player.setSource(QUrl.fromLocalFile(path))
                self._player.play()
                return
            except Exception:
                pass
        self._play_external(path)

    @staticmethod
    def _play_external(path: str) -> None:
        for cmd in (["canberra-gtk-play", "-f", path], ["paplay", path],
                    ["pw-play", path]):
            if shutil.which(cmd[0]):
                try:
                    subprocess.Popen(cmd, stdout=subprocess.DEVNULL,
                                     stderr=subprocess.DEVNULL)
                except OSError:
                    continue
                return
