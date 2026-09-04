"""
Verificação de versão nova.

É a ÚNICA parte do programa que toca a rede, e só quando alguém pede: o
botão "Check for updates" ou, se ligado, uma consulta por dia. Fora isso o app
continua o que sempre foi — lê sysfs e desenha.

Consulta a API pública de releases do GitHub, sem token e sem enviar nada além
do próprio pedido HTTP.
"""

from __future__ import annotations

import json
import re
import ssl
import urllib.error
import urllib.request
from dataclasses import dataclass

from PySide6.QtCore import QObject, QThread, Signal

from . import __version__

REPO = "gabrielmf1998/Corsair-VOID-Battery-Notifier"
API_URL = f"https://api.github.com/repos/{REPO}/releases/latest"
RELEASES_URL = f"https://github.com/{REPO}/releases"
TIMEOUT = 12


@dataclass
class Result:
    ok: bool = False
    newer: bool = False
    current: str = __version__
    latest: str = ""
    name: str = ""
    notes: str = ""
    url: str = RELEASES_URL
    error: str = ""


def parse_version(text: str) -> tuple:
    """'v2.1.0-beta' -> (2, 1, 0). Sem número nenhum vira (0,)."""
    nums = re.findall(r"\d+", text or "")
    return tuple(int(n) for n in nums[:4]) or (0,)


def is_newer(latest: str, current: str) -> bool:
    return parse_version(latest) > parse_version(current)


def fetch() -> Result:
    """Consulta síncrona. Chamada só de dentro da thread."""
    req = urllib.request.Request(
        API_URL,
        headers={"Accept": "application/vnd.github+json",
                 "User-Agent": f"corsair-void-notifier/{__version__}"})
    try:
        ctx = ssl.create_default_context()
        with urllib.request.urlopen(req, timeout=TIMEOUT, context=ctx) as resp:
            data = json.loads(resp.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return Result(ok=True, newer=False, latest=__version__,
                          error="no published release yet")
        return Result(error=f"HTTP {exc.code}")
    except urllib.error.URLError as exc:
        return Result(error=f"network unreachable ({exc.reason})")
    except (OSError, ValueError) as exc:
        return Result(error=str(exc))

    tag = str(data.get("tag_name") or "")
    return Result(
        ok=True,
        newer=is_newer(tag, __version__),
        latest=tag.lstrip("vV") or "?",
        name=str(data.get("name") or tag),
        notes=str(data.get("body") or "").strip(),
        url=str(data.get("html_url") or RELEASES_URL))


class Checker(QObject):
    """Roda a consulta fora da thread da interface."""

    finished = Signal(object)   # Result

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._thread: QThread | None = None

    @property
    def busy(self) -> bool:
        return self._thread is not None and self._thread.isRunning()

    def start(self) -> bool:
        if self.busy:
            return False

        outer = self

        class _Worker(QThread):
            def run(self) -> None:
                outer.finished.emit(fetch())

        self._thread = _Worker()
        self._thread.finished.connect(self._done)
        self._thread.start()
        return True

    def _done(self) -> None:
        """Soltar a referência sem esperar dá "QThread destroyed while running":
        entre o sinal `finished` e a saída de verdade ainda existe uma janela."""
        thread, self._thread = self._thread, None
        if thread is not None:
            thread.wait(2000)
            thread.deleteLater()
