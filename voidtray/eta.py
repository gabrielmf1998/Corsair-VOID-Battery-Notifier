"""
Estimativa de tempo restante.

O headset não expõe corrente nem tensão — o sysfs tem `capacity` inteiro e mais
nada. Então não existe ETA "do driver": a única forma honesta é MEDIR o que
acontece nesta máquina, neste headset, e só mostrar número quando houver
medida suficiente pra sustentá-lo. Enquanto não houver, o app diz o que falta
em vez de inventar.

**Descarregando** — dá pra medir ao vivo. O nível cai em degraus de 1%, então
guardamos (instante, nível) e ajustamos uma reta por mínimos quadrados na
janela recente. A reta local é o melhor previsor porque a curva de descarga de
lítio não é linear: o que interessa é o ritmo de AGORA, não a média da carga
inteira.

**Carregando** — impossível medir ao vivo: a leitura é por tensão e dispara pra
~100 assim que o cabo entra, então o nível mostrado fica congelado (ver
battery.py). O que sobra é aprender com as cargas que já aconteceram, e existem
duas medidas reais pra isso:

    cheio     plugou em X%, o driver disse Full depois de T   -> (100-X)/T
    parcial   plugou em X%, tirou, e a leitura assentou em Y  -> (Y-X)/T

Nas duas o ganho de porcentagem é real e o tempo é cronometrado. A taxa usada é
a MEDIANA das últimas medidas, que aguenta um ciclo estranho no meio.

Nada disso é chute: sem medida, `Estimate.text` vem vazio e `pending` explica
por quê.
"""

from __future__ import annotations

import json
import statistics
import time
from dataclasses import dataclass, field
from pathlib import Path

from .battery import STATE_DIR, Reading

STATE_FILE = STATE_DIR / "eta.json"

WINDOW_S = 3 * 3600        # só a janela recente entra no ajuste
SAMPLE_EVERY_S = 120       # ponto de tempo mesmo sem mudar de nível
MIN_SPAN_S = 20 * 60       # tempo mínimo observado pra publicar um número
MIN_DROP = 2               # queda mínima, em pontos percentuais
MIN_POINTS = 3
MAX_SAMPLES = 200

MAX_RATES = 8              # quantas cargas medidas ficam guardadas
MIN_CHARGE_S = 10 * 60     # carga curta demais não vira medida
MIN_CHARGE_GAIN = 3        # ganho pequeno demais também não
SETTLE_GRACE_S = 30 * 60   # prazo pra leitura assentar depois de desplugar

TOO_LONG_S = 36 * 3600     # acima disso não vale a pena fingir precisão


def human(seconds: float) -> str:
    """Duração em texto curto, sem falsa precisão."""
    seconds = max(0.0, seconds)
    if seconds < 90:
        return "a minute"
    minutes = int(round(seconds / 60))
    if minutes < 60:
        return f"{minutes} min"
    hours, minutes = divmod(minutes, 60)
    if hours >= 10:
        minutes = 0
    return f"{hours} h {minutes:02d} min" if minutes else f"{hours} h"


@dataclass
class Estimate:
    kind: str = ""             # empty | full
    seconds: float = 0.0
    text: str = ""             # vazio = não há número pra mostrar
    pending: str = ""          # o que falta pra ter número
    rate: float = 0.0          # %/h
    points: int = 0            # amostras no ajuste
    span: float = 0.0          # tempo coberto pelo ajuste
    learned: int = 0           # cargas medidas guardadas

    @property
    def ok(self) -> bool:
        return bool(self.text)


@dataclass
class _State:
    samples: list = field(default_factory=list)   # [[ts, nível]] descarregando
    rates: list = field(default_factory=list)     # [[ts, %/h, tipo]]
    charge: list | None = None                    # [ts, nível] carga em curso
    pending: list | None = None                   # [ts0, nível0, ts_fim]


class Estimator:
    """Mede o ritmo real e responde quanto falta."""

    def __init__(self, path: Path = STATE_FILE) -> None:
        self.path = path
        self.s = _State()
        self._load()

    # ── persistência ────────────────────────────────────────
    def _load(self) -> None:
        try:
            data = json.loads(self.path.read_text())
        except (OSError, ValueError):
            return
        try:
            self.s.samples = [[float(t), int(v)] for t, v in
                              data.get("samples", [])][-MAX_SAMPLES:]
            self.s.rates = [[float(t), float(r), str(k)] for t, r, k in
                            data.get("rates", [])][-MAX_RATES:]
            ch = data.get("charge")
            self.s.charge = [float(ch[0]), int(ch[1])] if ch else None
            pd = data.get("pending")
            self.s.pending = [float(pd[0]), int(pd[1]), float(pd[2])] if pd else None
        except (TypeError, ValueError, IndexError):
            self.s = _State()

    def _save(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps({
                "samples": self.s.samples,
                "rates": self.s.rates,
                "charge": self.s.charge,
                "pending": self.s.pending,
            }))
            tmp.replace(self.path)
        except OSError:
            pass

    def forget(self) -> None:
        self.s = _State()
        self._save()

    # ── coleta ──────────────────────────────────────────────
    def update(self, r: Reading, now: float | None = None) -> None:
        now = time.time() if now is None else now
        dirty = False

        if not r.present:
            # sem headset a série de descarga não vale mais: o tempo passa sem
            # que ninguém saiba se a bateria estava drenando ou desligada
            if self.s.samples:
                self.s.samples.clear()
                dirty = True
            if dirty:
                self._save()
            return

        if r.status == "charging":
            if self.s.samples:
                self.s.samples.clear()
                dirty = True
            if self.s.charge is None:
                self.s.charge = [now, int(r.level)]
                dirty = True
            if self.s.pending is not None:
                self.s.pending = None
                dirty = True

        elif r.status == "full":
            if self.s.charge is not None:
                ts0, lvl0 = self.s.charge
                dirty |= self._learn(now, ts0, lvl0, 100, "full")
                self.s.charge = None
                dirty = True
            self.s.pending = None

        else:   # discharging | settling
            if self.s.charge is not None:
                # desplugou antes de encher: a medida só fecha quando a tensão
                # assentar, senão o ganho sairia inflado
                self.s.pending = [self.s.charge[0], self.s.charge[1], now]
                self.s.charge = None
                dirty = True

            if r.status == "discharging" and not r.held:
                if self.s.pending is not None:
                    ts0, lvl0, ts_end = self.s.pending
                    if now - ts_end <= SETTLE_GRACE_S:
                        dirty |= self._learn(ts_end, ts0, lvl0, int(r.level),
                                             "partial")
                    self.s.pending = None
                    dirty = True

                last = self.s.samples[-1] if self.s.samples else None
                if (last is None or last[1] != int(r.level)
                        or now - last[0] >= SAMPLE_EVERY_S):
                    self.s.samples.append([now, int(r.level)])
                    dirty = True
                if last is not None and int(r.level) > last[1] + 1:
                    # subiu sem carregar: ou trocou de headset ou o driver
                    # mentiu; começar de novo é mais honesto que extrapolar
                    self.s.samples = [[now, int(r.level)]]
                    dirty = True

        if len(self.s.samples) > MAX_SAMPLES:
            self.s.samples = self.s.samples[-MAX_SAMPLES:]
            dirty = True
        if dirty:
            self._save()

    def _learn(self, ts: float, ts0: float, lvl0: int, lvl1: int,
               kind: str) -> bool:
        """Guarda uma taxa de carga medida. Devolve True se guardou."""
        seconds = ts - ts0
        gain = lvl1 - lvl0
        if seconds < MIN_CHARGE_S or gain < MIN_CHARGE_GAIN or lvl0 < 0:
            return False
        pph = gain / (seconds / 3600.0)
        if not 1.0 <= pph <= 240.0:
            return False
        self.s.rates.append([ts, round(pph, 3), kind])
        self.s.rates = self.s.rates[-MAX_RATES:]
        return True

    # ── cálculo ─────────────────────────────────────────────
    def _fit(self, now: float) -> tuple[float, int, float] | None:
        """(%/h caindo, pontos, segundos cobertos) por mínimos quadrados."""
        pts = [(t, v) for t, v in self.s.samples if now - t <= WINDOW_S]
        if len(pts) < MIN_POINTS:
            return None
        span = pts[-1][0] - pts[0][0]
        drop = pts[0][1] - pts[-1][1]
        if span < MIN_SPAN_S or drop < MIN_DROP:
            return None
        tbar = sum(t for t, _ in pts) / len(pts)
        vbar = sum(v for _, v in pts) / len(pts)
        num = sum((t - tbar) * (v - vbar) for t, v in pts)
        den = sum((t - tbar) ** 2 for t, _ in pts)
        if den <= 0:
            return None
        slope = num / den                      # % por segundo (negativo)
        pph = -slope * 3600.0
        if pph <= 0.2:
            return None
        return pph, len(pts), span

    def charge_rate(self) -> float | None:
        if not self.s.rates:
            return None
        return statistics.median(r[1] for r in self.s.rates)

    def estimate(self, r: Reading, now: float | None = None) -> Estimate:
        now = time.time() if now is None else now
        learned = len(self.s.rates)

        if not r.present:
            return Estimate(pending="headset disconnected", learned=learned)

        if r.status == "full":
            return Estimate(kind="full", text="fully charged", learned=learned)

        if r.status == "charging":
            rate = self.charge_rate()
            if rate is None:
                return Estimate(
                    kind="full", learned=learned,
                    pending="measuring this charge — a time appears once one "
                            "charge has been timed end to end")
            start_ts, start_lvl = (self.s.charge if self.s.charge
                                   else (now, int(r.level)))
            total = (100 - start_lvl) / rate * 3600.0
            left = total - (now - start_ts)
            if left <= 60:
                return Estimate(kind="full", seconds=0.0, rate=rate,
                                learned=learned, text="any minute now")
            return Estimate(kind="full", seconds=left, rate=rate,
                            learned=learned, text=f"{human(left)} to full")

        if r.held:
            return Estimate(pending="reading still settling after charging",
                            learned=learned)

        fit = self._fit(now)
        if fit is None:
            have = len(self.s.samples)
            return Estimate(
                learned=learned, points=have,
                pending="measuring the drain — needs about 20 minutes of use "
                        "and a 2% drop")
        pph, points, span = fit
        seconds = r.level / pph * 3600.0
        if seconds > TOO_LONG_S:
            return Estimate(kind="empty", seconds=seconds, rate=pph,
                            points=points, span=span, learned=learned,
                            text="more than a day left")
        return Estimate(kind="empty", seconds=seconds, rate=pph, points=points,
                        span=span, learned=learned, text=f"{human(seconds)} left")

    # ── transparência ───────────────────────────────────────
    def summary(self, r: Reading | None = None) -> str:
        """O que o app mediu, em texto — pra janela e pro diagnóstico."""
        lines = []
        fit = self._fit(time.time())
        if fit:
            pph, points, span = fit
            lines.append(f"drain {pph:.1f} %/h, fitted over {points} readings "
                         f"across {human(span)}")
        else:
            lines.append(f"drain not measured yet ({len(self.s.samples)} "
                         "readings in the window)")
        rate = self.charge_rate()
        if rate:
            kinds = ", ".join(sorted({k for _, _, k in self.s.rates}))
            lines.append(f"charge {rate:.1f} %/h, median of "
                         f"{len(self.s.rates)} timed charge(s) [{kinds}]")
        else:
            lines.append("charge not measured yet — no charge timed end to end")
        return "\n".join(lines)
