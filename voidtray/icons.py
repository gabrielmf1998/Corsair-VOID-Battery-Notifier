"""
Ícones desenhados em runtime com QPainter.

Tudo é vetor num espaço normalizado de 100x100, escalado para o tamanho pedido.
Assim o ícone fica nítido em 22px na bandeja e continua nítido em 128px na
notificação, sem carregar nenhum arquivo de imagem.

Cada estilo tem a SUA animação de carga — o raio genérico por cima de tudo
ficava preguiçoso.
"""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (QColor, QFont, QIcon, QPainter, QPainterPath, QPen,
                           QPixmap)

# tamanhos gerados no QIcon; a bandeja escolhe o que precisa
SIZES = (22, 32, 48, 64, 128)

# chave -> rótulo no menu (em inglês, como o resto da interface)
STYLES = {
    "headset":       "Headset",
    "void":          "VOID (sails on cup)",
    "corsair":       "Corsair sails",
    "corsair_badge": "Corsair badge",
    "corsair_ring":  "Corsair ring",
    "battery":       "Battery",
    "ring":          "Ring",
    "bars":          "Bars",
    "badge":         "Number badge",
}

# chave -> (rótulo, tipo, cor)   tipo: level | mono | fixed
SCHEMES = {
    "level":   ("Level (green / amber / red)", "level", None),
    "mono":    ("Monochrome", "mono", "#e6e6ea"),
    "corsair": ("Corsair yellow", "fixed", "#ffd200"),
    "cyan":    ("Cyan", "fixed", "#22d3ee"),
    "violet":  ("Violet", "fixed", "#a45cff"),
    "magenta": ("Magenta", "fixed", "#ff5ecb"),
    "amber":   ("Amber", "fixed", "#ffb020"),
    "green":   ("Green", "fixed", "#3ddc84"),
    "white":   ("White", "fixed", "#ffffff"),
}

C_HIGH = QColor("#3ddc84")
C_MID = QColor("#ffb020")
C_LOW = QColor("#ff453a")
C_DIM = QColor(255, 255, 255, 58)
C_SHADOW = QColor(0, 0, 0, 150)


def scheme_color(scheme: str, level: int) -> QColor:
    label, kind, fixed = SCHEMES.get(scheme, SCHEMES["level"])
    if kind == "level":
        if level < 20:
            return QColor(C_LOW)
        if level < 50:
            return QColor(C_MID)
        return QColor(C_HIGH)
    return QColor(fixed)


# ── utilidades ──────────────────────────────────────────────

def _clip_fill(p: QPainter, frac: float) -> None:
    """Restringe o desenho à fatia de baixo, proporcional a `frac`."""
    frac = max(0.0, min(1.0, frac))
    p.setClipRect(QRectF(0, 100 - 100 * frac, 100, 100 * frac))


def _pulse(phase: float, lo: float = 0.45) -> float:
    """0..1 oscilando suavemente."""
    return lo + (1 - lo) * (0.5 + 0.5 * math.cos(phase * 2 * math.pi))


def _lighter(c: QColor, amount: int = 160) -> QColor:
    return QColor(c).lighter(amount)


def _sails() -> tuple[QPainterPath, QPainterPath]:
    """Velas estilizadas, inspiradas na marca da Corsair."""
    right = QPainterPath(QPointF(52, 8))
    right.quadTo(96, 44, 74, 92)
    right.lineTo(52, 92)
    right.closeSubpath()

    left = QPainterPath(QPointF(44, 22))
    left.quadTo(10, 52, 26, 92)
    left.lineTo(44, 92)
    left.closeSubpath()
    return left, right


def _scan_band(p: QPainter, path: QPainterPath, color: QColor, phase: float) -> None:
    """Faixa de luz varrendo a forma de baixo pra cima (animação de carga)."""
    y = 100 - phase * 130 + 15
    p.save()
    p.setClipPath(path)
    p.setClipRect(QRectF(0, y - 16, 100, 32), Qt.IntersectClip)
    c = _lighter(color, 190)
    c.setAlpha(190)
    p.setPen(Qt.NoPen)
    p.setBrush(c)
    p.drawRect(QRectF(0, y - 16, 100, 32))
    p.restore()


def _arc_chase(p: QPainter, rect: QRectF, color: QColor, phase: float,
               width: float) -> None:
    """Segmento brilhante orbitando o anel."""
    start = int((225 - phase * 360) * 16)
    p.setPen(QPen(_lighter(color, 190), width, Qt.SolidLine, Qt.RoundCap))
    p.drawArc(rect, start, -55 * 16)


def _bolt_path() -> QPainterPath:
    pts = [(56, 30), (38, 56), (49, 56), (44, 74), (62, 47), (51, 47), (56, 30)]
    path = QPainterPath(QPointF(*pts[0]))
    for pt in pts[1:]:
        path.lineTo(QPointF(*pt))
    path.closeSubpath()
    return path


def _draw_bolt(p: QPainter, alpha: float, scale: float = 1.0) -> None:
    c = QColor("#ffffff")
    c.setAlphaF(max(0.0, min(1.0, alpha)))
    p.save()
    p.setClipping(False)
    if scale != 1.0:
        p.translate(50, 50)
        p.scale(scale, scale)
        p.translate(-50, -50)
    p.setPen(QPen(C_SHADOW, 5, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.drawPath(_bolt_path())
    p.setPen(Qt.NoPen)
    p.setBrush(c)
    p.drawPath(_bolt_path())
    p.restore()


# ── estilos ─────────────────────────────────────────────────

def _headband(p: QPainter, color: QColor, frac: float, charging: bool,
              phase: float) -> QRectF:
    band_rect = QRectF(16, 12, 68, 68)
    band = QPainterPath()
    band.moveTo(16, 62)
    band.arcTo(band_rect, 180, -180)

    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(C_DIM, 9, Qt.SolidLine, Qt.RoundCap))
    p.drawPath(band)
    p.save()
    _clip_fill(p, frac)
    p.setPen(QPen(color, 9, Qt.SolidLine, Qt.RoundCap))
    p.drawPath(band)
    p.restore()

    if charging:
        # pulso de energia correndo pela haste
        p.setPen(QPen(_lighter(color, 200), 9, Qt.SolidLine, Qt.RoundCap))
        p.drawArc(band_rect, int((180 - phase * 180) * 16), -34 * 16)
    return band_rect


def _cups(p: QPainter, color: QColor, frac: float) -> tuple[QRectF, QRectF]:
    left, right = QRectF(8, 52, 22, 38), QRectF(70, 52, 22, 38)
    path = QPainterPath()
    path.addRoundedRect(left, 8, 8)
    path.addRoundedRect(right, 8, 8)
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(C_DIM, 6))
    p.drawPath(path)
    p.save()
    _clip_fill(p, frac)
    p.setPen(Qt.NoPen)
    p.setBrush(color)
    p.drawPath(path)
    p.restore()
    return left, right


def _paint_headset(p: QPainter, frac, color, charging, phase) -> None:
    _headband(p, color, frac, charging, phase)
    _cups(p, color, frac)
    if charging:
        _draw_bolt(p, _pulse(phase), 0.78)


def _paint_void(p: QPainter, frac, color, charging, phase) -> None:
    """Headset com as velas da Corsair estampadas na concha."""
    _headband(p, color, frac, charging, phase)
    left, right = QRectF(6, 50, 26, 42), QRectF(68, 50, 26, 42)
    path = QPainterPath()
    path.addRoundedRect(left, 9, 9)
    path.addRoundedRect(right, 9, 9)
    p.setPen(QPen(C_DIM, 6))
    p.setBrush(Qt.NoBrush)
    p.drawPath(path)
    p.save()
    _clip_fill(p, frac)
    p.setPen(Qt.NoPen)
    p.setBrush(color)
    p.drawPath(path)
    p.restore()

    # velas miniatura na concha direita
    p.save()
    p.translate(right.center().x(), right.center().y())
    p.scale(0.22, 0.22)
    p.translate(-50, -55)
    sl, sr = _sails()
    p.setPen(Qt.NoPen)
    mark = QColor("#0d0d10") if frac > 0.45 else QColor(color)
    if charging:
        mark = _lighter(color, int(120 + 90 * _pulse(phase)))
    p.setBrush(mark)
    p.drawPath(sl)
    p.drawPath(sr)
    p.restore()


def _paint_corsair(p: QPainter, frac, color, charging, phase) -> None:
    left, right = _sails()
    for path in (left, right):
        p.setPen(QPen(C_DIM, 5, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.setBrush(Qt.NoBrush)
        p.drawPath(path)
    p.save()
    _clip_fill(p, frac)
    p.setPen(Qt.NoPen)
    p.setBrush(color)
    p.drawPath(left)
    p.drawPath(right)
    p.restore()
    if charging:
        # vento nas velas: faixa de luz subindo
        for path in (left, right):
            _scan_band(p, path, color, phase)


def _paint_corsair_badge(p: QPainter, frac, color, charging, phase) -> None:
    badge = QRectF(8, 8, 84, 84)
    p.setPen(QPen(C_DIM, 6))
    p.setBrush(Qt.NoBrush)
    p.drawRoundedRect(badge, 20, 20)

    fill_frac = frac + (1 - frac) * phase if charging else frac
    p.save()
    p.setClipRect(QRectF(0, 100 - 100 * min(1.0, fill_frac), 100, 100))
    p.setPen(Qt.NoPen)
    p.setBrush(color)
    p.drawRoundedRect(badge, 20, 20)
    p.restore()

    p.save()
    p.translate(50, 52)
    p.scale(0.62, 0.62)
    p.translate(-50, -50)
    sl, sr = _sails()
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#0d0d10") if fill_frac > 0.5 else color)
    p.drawPath(sl)
    p.drawPath(sr)
    p.restore()


def _paint_corsair_ring(p: QPainter, frac, color, charging, phase) -> None:
    rect = QRectF(9, 9, 82, 82)
    start, span = 225 * 16, -270 * 16
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(C_DIM, 9, Qt.SolidLine, Qt.RoundCap))
    p.drawArc(rect, start, span)
    if frac > 0.005:
        p.setPen(QPen(color, 9, Qt.SolidLine, Qt.RoundCap))
        p.drawArc(rect, start, int(span * frac))
    if charging:
        _arc_chase(p, rect, color, phase, 9)

    p.save()
    p.translate(50, 54)
    p.scale(0.5, 0.5)
    p.translate(-50, -50)
    sl, sr = _sails()
    p.setPen(Qt.NoPen)
    p.setBrush(color if not charging else _lighter(color, int(110 + 80 * _pulse(phase))))
    p.drawPath(sl)
    p.drawPath(sr)
    p.restore()


def _paint_battery(p: QPainter, frac, color, charging, phase) -> None:
    body = QRectF(10, 30, 72, 40)
    p.setPen(QPen(C_DIM, 7, Qt.SolidLine, Qt.SquareCap, Qt.MiterJoin))
    p.setBrush(Qt.NoBrush)
    p.drawRoundedRect(body, 7, 7)
    p.setPen(Qt.NoPen)
    p.setBrush(C_DIM)
    p.drawRoundedRect(QRectF(83, 41, 8, 18), 3, 3)

    inner = QRectF(17, 37, 58, 26)
    f = frac + (1 - frac) * phase if charging else frac
    p.setBrush(color)
    p.drawRoundedRect(
        QRectF(inner.x(), inner.y(), max(2.0, inner.width() * min(1.0, f)),
               inner.height()), 3, 3)
    if charging:
        _draw_bolt(p, _pulse(phase), 0.72)


def _paint_ring(p: QPainter, frac, color, level, charging, phase,
                show_text: bool) -> None:
    rect = QRectF(14, 14, 72, 72)
    start, span = 225 * 16, -270 * 16
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(C_DIM, 11, Qt.SolidLine, Qt.RoundCap))
    p.drawArc(rect, start, span)
    if frac > 0.005:
        p.setPen(QPen(color, 11, Qt.SolidLine, Qt.RoundCap))
        p.drawArc(rect, start, int(span * frac))
    if charging:
        _arc_chase(p, rect, color, phase, 11)

    if show_text:
        f = QFont()
        f.setPixelSize(34)
        f.setBold(True)
        p.setFont(f)
        p.setPen(QPen(color))
        p.drawText(QRectF(14, 30, 72, 44), Qt.AlignCenter, str(level))
    else:
        p.setPen(Qt.NoPen)
        p.setBrush(color)
        p.drawEllipse(QPointF(50, 50), 9, 9)


def _paint_bars(p: QPainter, frac, color, charging, phase) -> None:
    n = 5
    lit = frac * n
    # carregando: as barras acima do nível acendem em sequência, em laço
    sweep = phase * (n + 0.6)
    p.setPen(Qt.NoPen)
    for i in range(n):
        h = 24 + i * 14
        rect = QRectF(11 + i * 17, 92 - h, 12, h)
        on = lit >= i + 0.55
        partial = (not on) and (lit > i)

        p.setBrush(color if on else C_DIM)
        p.drawRoundedRect(rect, 3, 3)
        if partial:
            frag = rect.height() * (lit - i)
            p.setBrush(color)
            p.drawRoundedRect(
                QRectF(rect.x(), rect.bottom() - frag, rect.width(), frag), 3, 3)
        if charging and not on and sweep > i:
            c = _lighter(color, 170)
            c.setAlphaF(max(0.0, min(1.0, 1.0 - (sweep - i) * 0.8)))
            p.setBrush(c)
            p.drawRoundedRect(rect, 3, 3)


def _paint_badge(p: QPainter, frac, color, level, charging, phase,
                 size: int) -> None:
    """Número dentro de um selo que enche — bem melhor que o número solto."""
    badge = QRectF(6, 20, 88, 60)
    p.setPen(QPen(C_DIM, 6))
    p.setBrush(Qt.NoBrush)
    p.drawRoundedRect(badge, 16, 16)

    f = frac + (1 - frac) * phase if charging else frac
    f = min(1.0, f)
    p.save()
    p.setClipRect(QRectF(0, badge.bottom() - badge.height() * f, 100,
                         badge.height() * f + 1))
    p.setPen(Qt.NoPen)
    p.setBrush(color)
    p.drawRoundedRect(badge, 16, 16)
    p.restore()

    txt = str(level) if level < 100 else "99+"
    font = QFont()
    font.setPixelSize(46 if len(txt) < 3 else 34)
    font.setBold(True)
    p.setFont(font)
    # número vazado quando o selo está cheio, cor do nível quando vazio
    p.setPen(QPen(QColor("#0d0d10") if f > 0.55 else color))
    p.drawText(badge, Qt.AlignCenter, txt)

    # sublinhado fino marcando o nível real mesmo durante a animação
    p.setPen(Qt.NoPen)
    p.setBrush(C_DIM)
    p.drawRoundedRect(QRectF(10, 86, 80, 6), 3, 3)
    p.setBrush(color)
    p.drawRoundedRect(QRectF(10, 86, max(4.0, 80 * frac), 6), 3, 3)


def _paint_absent(p: QPainter) -> None:
    c = QColor("#e6e6ea")
    c.setAlpha(90)
    p.setPen(QPen(c, 8, Qt.SolidLine, Qt.RoundCap))
    p.setBrush(Qt.NoBrush)
    p.drawEllipse(QRectF(14, 14, 72, 72))
    p.drawLine(QPointF(29, 29), QPointF(71, 71))


# ── composição ──────────────────────────────────────────────

def _render(size: int, style: str, level: int, status: str, phase: float,
            scheme: str, present: bool) -> QPixmap:
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing, True)
    p.setRenderHint(QPainter.TextAntialiasing, True)
    p.scale(size / 100.0, size / 100.0)

    if not present:
        _paint_absent(p)
        p.end()
        return pm

    color = scheme_color(scheme, level)
    frac = level / 100.0
    charging = status == "charging"

    # bateria baixa descarregando pulsa, em qualquer esquema de cor
    if not charging and level < 20 and status in ("discharging", "settling"):
        color.setAlphaF(_pulse(phase, 0.5))

    if style == "headset":
        _paint_headset(p, frac, color, charging, phase)
    elif style == "void":
        _paint_void(p, frac, color, charging, phase)
    elif style == "corsair":
        _paint_corsair(p, frac, color, charging, phase)
    elif style == "corsair_badge":
        _paint_corsair_badge(p, frac, color, charging, phase)
    elif style == "corsair_ring":
        _paint_corsair_ring(p, frac, color, charging, phase)
    elif style == "battery":
        _paint_battery(p, frac, color, charging, phase)
    elif style == "ring":
        _paint_ring(p, frac, color, level, charging, phase,
                    size >= 32 and not charging)
    elif style == "bars":
        _paint_bars(p, frac, color, charging, phase)
    else:
        _paint_badge(p, frac, color, level, charging, phase, size)

    p.end()
    return pm


def make_icon(style: str, level: int, status: str, phase: float = 0.0,
              scheme: str = "level", present: bool = True) -> QIcon:
    icon = QIcon()
    for s in SIZES:
        icon.addPixmap(_render(s, style, level, status, phase, scheme, present))
    return icon


def animates(status: str, level: int) -> bool:
    """Só anima quando há motivo — fora disso o timer fica parado."""
    return status == "charging" or (
        level < 20 and status in ("discharging", "settling"))
