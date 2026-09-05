"""
Estimativa de tempo restante.

O headset não expõe corrente nem tensão — o sysfs tem `capacity` inteiro e mais
nada. Então não existe ETA "do driver": a única forma honesta é MEDIR o que
acontece nesta máquina, neste headset, e só mostrar número quando houver medida
suficiente pra sustentá-lo. Enquanto não houver, o app diz o que falta, com o
progresso, em vez de inventar.

**Descarregando.** A 2.1 ajustava uma reta numa janela contígua de 3 h e jogava
a série fora toda vez que o headset sumia. Num fone que dorme sozinho isso
nunca acumulava: rodou 16 h e a série tinha 5 pontos.

Agora a medida é acumulada leitura a leitura, em baldes de uma hora: cada volta
soma o tempo desde a leitura anterior e a diferença de nível dela. Desligar o
fone não apaga nada — só corta o par, porque ninguém sabe o que a bateria fez
enquanto o fone esteve fora. Dois dias de sessões curtas somam tanto quanto uma
sessão longa.

Guardar pontos esparsos e reconstruir o tempo depois NÃO funciona, e a conta
mostra por quê: com ponto a cada 120 s, uma sessão de 4 min guarda dois pontos,
o intervalo entre eles mede 2 min, e o tempo observado sai pela metade — a taxa
dobra. Medido: 9 %/h onde a verdade era 5. Por isso o tempo é somado quando é
observado, não deduzido dos carimbos.

**O aquecimento não é frescura.** Medido nesta máquina: ao ligar o headset a
leitura caiu 72 -> 65 em 4 minutos, 105 %/h. Bateria nenhuma cai assim — é a
tensão assentando sob carga, o mesmo fenômeno que faz a leitura disparar quando
o cabo entra (ver battery.py). Sem descartar esses primeiros minutos, parar de
limpar a série só trocaria "sem número" por "número errado".

**Carregando** — impossível medir ao vivo: a leitura fica congelada. O que sobra
é aprender com cargas que TERMINARAM, e existem duas medidas reais:

    cheio     plugou em X%, o driver disse Full depois de T   -> (100-X)/T
    parcial   plugou em X%, tirou, e a leitura assentou em Y  -> (Y-X)/T

Uma carga completa medida ponta a ponta vale mais que um pedaço, então quando
há medida `full` ela manda. Taxa abaixo de 5 %/h é descartada: significaria mais
de 20 h pra encher, ou seja, o cabo não estava carregando de verdade.
"""

from __future__ import annotations

import json
import statistics
import time
from dataclasses import dataclass, field
from pathlib import Path

from .battery import STATE_DIR, Reading

STATE_FILE = STATE_DIR / "eta.json"

WINDOW_S = 48 * 3600        # evidência vale por dois dias
BUCKET_S = 3600             # granularidade com que a evidência envelhece
MAX_GAP_S = 150             # par com buraco maior que isso não conta
WARMUP_S = 240              # tensão assentando depois que o fone liga
MIN_OBSERVED_S = 15 * 60    # tempo observado mínimo, somando tudo
MIN_DROP = 2                # queda mínima somada, em pontos percentuais

MAX_RATES = 8               # quantas cargas medidas ficam guardadas
MIN_CHARGE_S = 10 * 60      # carga curta demais não vira medida
MIN_CHARGE_GAIN = 3         # ganho pequeno demais também não
MIN_CHARGE_RATE = 5.0       # abaixo disso o cabo não estava carregando
MAX_CHARGE_RATE = 240.0
SETTLE_GRACE_S = 30 * 60    # prazo pra leitura assentar depois de desplugar

TOO_LONG_S = 36 * 3600      # acima disso não vale a pena fingir precisão

STATE_VERSION = 3           # 1 e 2 guardavam amostras; 3 guarda baldes medidos

# Balde inteiro com mais que isso é assentamento de tensão que escapou do
# aquecimento, não consumo — a bateria mais fraca desta família dura horas.
ABSURD_RATE = 60.0

# O corte de corrente sai de graça: depois de qualquer interrupção o
# aquecimento garante >= WARMUP_S sem amostra, o que é maior que MAX_GAP_S.
assert WARMUP_S > MAX_GAP_S


def human(seconds: float) -> str:
    """Duração em texto curto, sem falsa precisão."""
    seconds = max(0.0, seconds)
    if seconds < 30:
        return "under a minute"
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
    observed: float = 0.0      # tempo somado das correntes
    drop: float = 0.0          # queda somada
    learned: int = 0           # cargas medidas guardadas
    source: str = ""           # de que tipo de carga veio a taxa

    @property
    def ok(self) -> bool:
        return bool(self.text)


@dataclass
class _State:
    buckets: list = field(default_factory=list)   # [[hora, segundos, queda]]
    rates: list = field(default_factory=list)     # [[ts, %/h, tipo]]
    charge: list | None = None                    # [ts, nível] carga em curso
    pending: list | None = None                   # [ts0, nível0, ts_fim]


class Estimator:
    """Mede o ritmo real e responde quanto falta."""

    def __init__(self, path: Path = STATE_FILE) -> None:
        self.path = path
        self.s = _State()
        # começo da presença atual; não é persistido de propósito, porque
        # depois de um reinício não dá pra saber se o fone acabou de ligar
        self.seen_since = 0.0
        self.last_ts = 0.0
        self.last_level = -1
        self._load()

    # ── persistência ────────────────────────────────────────
    def _load(self) -> None:
        try:
            data = json.loads(self.path.read_text())
        except (OSError, ValueError):
            return
        try:
            # Antes da v3 o estado guardava amostras, colhidas sem descartar o
            # aquecimento: carregam a queda falsa de logo depois de ligar o fone,
            # e o tempo delas era deduzido errado. Só as cargas medidas seguem.
            old = int(data.get("v", 1)) < STATE_VERSION
            self.s.buckets = [] if old else [
                [float(b), float(o), float(d)] for b, o, d in
                data.get("buckets", [])]
            # taxas fora da faixa plausível são varridas na leitura, senão uma
            # medida ruim guardada antes continuaria pesando pra sempre
            self.s.rates = [[float(t), float(r), str(k)] for t, r, k in
                            data.get("rates", [])
                            if MIN_CHARGE_RATE <= float(r) <= MAX_CHARGE_RATE
                            ][-MAX_RATES:]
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
                "v": STATE_VERSION,
                "buckets": [[b, round(o, 1), round(d, 3)]
                            for b, o, d in self.s.buckets],
                "rates": self.s.rates,
                "charge": self.s.charge,
                "pending": self.s.pending,
            }))
            tmp.replace(self.path)
        except OSError:
            pass

    def forget(self) -> None:
        self.s = _State()
        self.seen_since = 0.0
        self.last_ts = 0.0
        self.last_level = -1
        self._save()

    # ── coleta ──────────────────────────────────────────────
    def update(self, r: Reading, now: float | None = None) -> None:
        now = time.time() if now is None else now
        dirty = False

        if not r.present:
            # a medida NÃO é apagada: o que já foi observado continua valendo.
            # Só o par é cortado, porque ninguém sabe o que aconteceu com a
            # bateria enquanto o fone esteve fora.
            self.seen_since = 0.0
            self.last_ts = 0.0
            return

        if r.status == "charging":
            self.seen_since = 0.0
            self.last_ts = 0.0
            if self.s.charge is None:
                self.s.charge = [now, int(r.level)]
                dirty = True
            if self.s.pending is not None:
                self.s.pending = None
                dirty = True

        elif r.status == "full":
            self.seen_since = 0.0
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
                self.seen_since = 0.0
                self.last_ts = 0.0
                dirty = True

            if r.status == "discharging" and not r.held:
                if self.seen_since <= 0.0:
                    self.seen_since = now
                elif now - self.seen_since >= WARMUP_S:
                    dirty |= self._collect(r, now)

        if dirty:
            self._save()

    def _collect(self, r: Reading, now: float) -> bool:
        """Soma o tempo observado e a queda desta leitura."""
        dirty = False
        if self.s.pending is not None:
            ts0, lvl0, ts_end = self.s.pending
            if now - ts_end <= SETTLE_GRACE_S:
                dirty |= self._learn(ts_end, ts0, lvl0, int(r.level), "partial")
            self.s.pending = None
            dirty = True

        level = int(r.level)
        gap = now - self.last_ts if self.last_ts else 0.0
        if 0 < gap <= MAX_GAP_S and self.last_level >= 0:
            # diferença com sinal: oscilação de 1% pra cima e pra baixo se anula
            # sozinha em vez de virar queda duas vezes
            self._add(now, gap, self.last_level - level)
            dirty = True
        self.last_ts, self.last_level = now, level
        return dirty

    def _add(self, now: float, seconds: float, drop: float) -> None:
        key = float(int(now // BUCKET_S) * BUCKET_S)
        if self.s.buckets and self.s.buckets[-1][0] == key:
            self.s.buckets[-1][1] += seconds
            self.s.buckets[-1][2] += drop
        else:
            self.s.buckets.append([key, seconds, drop])
        if self.s.buckets and now - self.s.buckets[0][0] > WINDOW_S:
            self.s.buckets = [b for b in self.s.buckets
                              if now - b[0] <= WINDOW_S]

    def _learn(self, ts: float, ts0: float, lvl0: int, lvl1: int,
               kind: str) -> bool:
        """Guarda uma taxa de carga medida. Devolve True se guardou."""
        seconds = ts - ts0
        gain = lvl1 - lvl0
        if seconds < MIN_CHARGE_S or gain < MIN_CHARGE_GAIN or lvl0 < 0:
            return False
        pph = gain / (seconds / 3600.0)
        if not MIN_CHARGE_RATE <= pph <= MAX_CHARGE_RATE:
            return False
        self.s.rates.append([ts, round(pph, 3), kind])
        self.s.rates = self.s.rates[-MAX_RATES:]
        return True

    # ── cálculo ─────────────────────────────────────────────
    def _usable(self, now: float) -> list:
        """Baldes dentro da janela, fora os que não podem ser consumo."""
        out = []
        for key, seconds, drop in self.s.buckets:
            if now - key > WINDOW_S or seconds <= 0:
                continue
            if drop >= 2 and drop / (seconds / 3600.0) > ABSURD_RATE:
                continue
            out.append([key, seconds, drop])
        return out

    def _observed(self, now: float) -> tuple[float, float]:
        """(tempo somado, queda somada)."""
        usable = self._usable(now)
        seconds = sum(b[1] for b in usable)
        drop = max(0.0, sum(b[2] for b in usable))
        return seconds, drop

    def drain_rate(self, now: float | None = None) -> tuple[float, float, float] | None:
        """(%/h, tempo observado, queda) — None enquanto não houver prova."""
        now = time.time() if now is None else now
        seconds, drop = self._observed(now)
        if seconds < MIN_OBSERVED_S or drop < MIN_DROP:
            return None
        pph = drop / (seconds / 3600.0)
        if pph <= 0.2:
            return None
        return pph, seconds, drop

    def charge_rate(self) -> tuple[float, str] | None:
        """(%/h, origem). Carga completa medida ponta a ponta manda."""
        if not self.s.rates:
            return None
        full = [r for _, r, k in self.s.rates if k == "full"]
        if full:
            return statistics.median(full), "full charge(s)"
        return (statistics.median(r for _, r, _ in self.s.rates),
                "partial charge(s)")

    def estimate(self, r: Reading, now: float | None = None) -> Estimate:
        now = time.time() if now is None else now
        learned = len(self.s.rates)

        if not r.present:
            return Estimate(pending="headset disconnected", learned=learned)

        if r.status == "full":
            return Estimate(kind="full", text="fully charged", learned=learned)

        if r.status == "charging":
            found = self.charge_rate()
            if found is None:
                return Estimate(
                    kind="full", learned=learned,
                    pending="measuring this charge — a time appears once one "
                            "charge has been timed end to end")
            rate, source = found
            start_ts, start_lvl = (self.s.charge if self.s.charge
                                   else (now, int(r.level)))
            total = (100 - start_lvl) / rate * 3600.0
            left = total - (now - start_ts)
            if left <= 60:
                return Estimate(kind="full", seconds=0.0, rate=rate,
                                learned=learned, source=source,
                                text="any minute now")
            return Estimate(kind="full", seconds=left, rate=rate,
                            learned=learned, source=source,
                            text=f"{human(left)} to full")

        if r.held:
            return Estimate(pending="reading still settling after charging",
                            learned=learned)

        seconds, drop = self._observed(now)
        if self.seen_since > 0 and now - self.seen_since < WARMUP_S:
            left = WARMUP_S - (now - self.seen_since)
            return Estimate(
                learned=learned, observed=seconds, drop=drop,
                pending=f"letting the reading settle after power-on "
                        f"({int(left)}s) — it sags for a few minutes")

        found = self.drain_rate(now)
        if found is None:
            need_t = max(0.0, MIN_OBSERVED_S - seconds)
            need_d = max(0, MIN_DROP - drop)
            parts = []
            if need_t > 0:
                parts.append(f"{human(need_t)} more use")
            if need_d > 0:
                parts.append(f"{need_d:.0f}% more drop")
            return Estimate(
                learned=learned, observed=seconds, drop=drop,
                pending="measuring the drain — "
                        + (" and ".join(parts) if parts else "almost there")
                        + f" (so far {human(seconds)} watched, {drop:.1f}% down)")

        pph, seconds, drop = found
        left = r.level / pph * 3600.0
        if left > TOO_LONG_S:
            return Estimate(kind="empty", seconds=left, rate=pph,
                            observed=seconds, drop=drop, learned=learned,
                            text="more than a day left")
        return Estimate(kind="empty", seconds=left, rate=pph, observed=seconds,
                        drop=drop, learned=learned, text=f"{human(left)} left")

    # ── transparência ───────────────────────────────────────
    def summary(self, r: Reading | None = None) -> str:
        """O que o app mediu, em texto — pra janela e pro diagnóstico."""
        now = time.time()
        lines = []
        found = self.drain_rate(now)
        hours = len(self._usable(now))
        if found:
            pph, seconds, drop = found
            lines.append(f"drain {pph:.1f} %/h — {drop:.1f}% lost over "
                         f"{human(seconds)} watched, across {hours} hour(s)")
        else:
            seconds, drop = self._observed(now)
            lines.append(f"drain not measured yet — {human(seconds)} watched, "
                         f"{drop:.1f}% down, across {hours} hour(s); "
                         f"needs {human(MIN_OBSERVED_S)} and {MIN_DROP}%")
        found = self.charge_rate()
        if found:
            rate, source = found
            lines.append(f"charge {rate:.1f} %/h — median of "
                         f"{len(self.s.rates)} timed charge(s), using the "
                         f"{source}")
        else:
            lines.append("charge not measured yet — no charge timed end to end")
        return "\n".join(lines)
