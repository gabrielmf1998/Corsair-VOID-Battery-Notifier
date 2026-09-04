"""
Leitura da bateria do headset Corsair VOID.

Por que isto não é um `cat capacity`:

O medidor do headset é por TENSÃO, não conta carga. Ao ligar o cabo, a tensão
nos terminais sobe imediatamente e a leitura dispara — com a bateria zerada o
driver reporta ~90%. Medido: headset desligou por bateria morta, foi conectado,
e o driver passou a reportar 88..93 oscilando.

Não existe offset constante que corrija isso. O comentário do próprio driver
(drivers/hid/hid-corsair-void.c) diz "Seems to report ~54 higher than reality
when charging. Capped at 100" — mas é uma média que erra feio nos extremos, e o
driver não aplica correção nenhuma. Subtrair 54 de 88 daria 34% numa bateria
vazia.

Solução: enquanto carrega, a leitura é descartada e seguramos o último valor
confiável (o último lido descarregando e já assentado).
"""

from __future__ import annotations

import glob
import json
import time
from dataclasses import dataclass
from pathlib import Path

# A tensão leva ~2 min pra assentar depois que o cabo sai. Antes disso a leitura
# ainda está inflada, então continuamos segurando o valor.
SETTLE_SECONDS = 150

STATE_DIR = Path.home() / ".local/state/void-tray"
STATE_FILE = STATE_DIR / "state.json"

# O índice do device muda a cada reconexão do dongle -> glob, nunca caminho fixo.
GLOB = "/sys/class/power_supply/corsair-void-*-battery"


@dataclass(frozen=True)
class Reading:
    present: bool = False
    level: int = 0           # o que mostrar (0-100)
    raw: int = 0             # o que o driver disse, sem filtro
    held: bool = False       # True = valor segurado, não é leitura ao vivo
    status: str = "absent"   # charging | discharging | settling | full | absent
    model: str = ""

    @property
    def label(self) -> str:
        if not self.present:
            return "no headset"
        return f"{'~' if self.held else ''}{self.level}%"

    @property
    def status_en(self) -> str:
        return {
            "charging": "charging",
            "discharging": "on battery",
            "settling": "reading settling",
            "full": "fully charged",
            "absent": "disconnected",
        }.get(self.status, self.status)


def _read(path: Path) -> str:
    try:
        return path.read_text().strip()
    except OSError:
        return ""


class BatteryMonitor:
    """Lê o sysfs e aplica a política de valor segurado."""

    def __init__(self) -> None:
        self._last_good: int | None = None
        self._last_charge: float = 0.0
        self._load_state()

    # ── persistência ────────────────────────────────────────
    def _load_state(self) -> None:
        try:
            data = json.loads(STATE_FILE.read_text())
            lg = data.get("last_good")
            self._last_good = int(lg) if lg is not None else None
            self._last_charge = float(data.get("last_charge", 0.0))
        except (OSError, ValueError, TypeError):
            pass

    def _save_state(self) -> None:
        try:
            STATE_DIR.mkdir(parents=True, exist_ok=True)
            tmp = STATE_FILE.with_suffix(".tmp")
            tmp.write_text(json.dumps(
                {"last_good": self._last_good, "last_charge": self._last_charge}))
            tmp.replace(STATE_FILE)
        except OSError:
            pass

    # ── leitura ─────────────────────────────────────────────
    def read(self) -> Reading:
        paths = sorted(glob.glob(GLOB))
        if not paths:
            return Reading()

        base = Path(paths[0])
        cap_txt = _read(base / "capacity")
        status = _read(base / "status")
        if not cap_txt:
            return Reading()

        try:
            raw = max(0, min(100, int(cap_txt)))
        except ValueError:
            return Reading()

        model = _read(base / "model_name") or "Corsair VOID"
        now = time.time()

        if status == "Charging":
            self._last_charge = now
            level = self._last_good if self._last_good is not None else 0
            out = Reading(True, level, raw, True, "charging", model)

        elif status == "Full":
            self._last_good = 100
            out = Reading(True, 100, raw, False, "full", model)

        else:  # Discharging / Not charging / Unknown
            if now - self._last_charge < SETTLE_SECONDS:
                level = self._last_good if self._last_good is not None else raw
                out = Reading(True, level, raw, True, "settling", model)
            else:
                self._last_good = raw
                out = Reading(True, raw, raw, False, "discharging", model)

        self._save_state()
        return out

    def diagnostics(self) -> str:
        """Texto colável para depurar o que o driver está reportando."""
        from . import __version__
        paths = sorted(glob.glob(GLOB))
        if not paths:
            return (f"corsair-void-notifier {__version__}\n"
                    "no corsair-void-*-battery device found\n"
                    "battery reporting needs hid-corsair-void (Linux >= 6.13) "
                    "and a wireless VOID")
        base = Path(paths[0])
        r = self.read()
        return (
            f"app             corsair-void-notifier {__version__}\n"
            f"device          {base}\n"
            f"model_name      {_read(base / 'model_name')}\n"
            f"capacity        {_read(base / 'capacity')}  (raw, unfiltered)\n"
            f"status          {_read(base / 'status')}\n"
            f"displayed       {r.label}  ({r.status_en})\n"
            f"held            {r.held}\n"
            f"last_good       {self._last_good}\n"
            f"since charging  {int(time.time() - self._last_charge)}s\n"
        )
