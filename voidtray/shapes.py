"""
Formas dos ícones.

Cada estilo devolve um `Geom` puramente geométrico (espaço 100x100, sem cor e
sem nível), então dá pra cachear: a geometria só muda quando o estilo ou a
espessura mudam, nunca a cada quadro de animação.

O contrato é estreito de propósito, porque é ele que deixa QUALQUER efeito
funcionar com QUALQUER forma:

    body   silhueta preenchível — serve de traço apagado, de recorte pros
           efeitos (brilho, faísca, varredura) e de fonte do glow
    route  linha de centro, quando existe — o cometa corre por ela e o modo
           "progress" preenche por ela
    axis   'v' enche de baixo pra cima, 'h' da esquerda pra direita
    over   detalhes desenhados por cima (velas, número), já com o nível
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Callable

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (QColor, QFont, QPainter, QPainterPath,
                           QPainterPathStroker, QPen)

# chave -> rótulo no menu (interface toda em inglês)
STYLES: dict[str, str] = {
    "headset":        "Headset",
    "headset_solid":  "Headset (solid)",
    "void":           "VOID — sails on cup",
    "boom":           "Headset with boom mic",
    "corsair":        "Corsair sails",
    "corsair_badge":  "Corsair badge",
    "corsair_ring":   "Corsair ring",
    "corsair_shield": "Corsair shield",
    "battery":        "Battery",
    "battery_vert":   "Battery (upright)",
    "bolt_battery":   "Battery with bolt",
    "ring":           "Ring gauge",
    "dual_ring":      "Double ring",
    "arc_gauge":      "Arc gauge",
    "bars":           "Bars",
    "dots":           "Dots",
    "ticks":          "Segmented ring",
    "capsule":        "Capsule",
    "hex":            "Hexagon",
    "shield":         "Shield",
    "droplet":        "Tank",
    "badge":          "Number badge",
    "chip":           "Cell",
}

# estilos onde cabe o número sobreposto
NUMBER_STYLES = {"ring", "dual_ring", "badge", "droplet", "hex", "shield",
                 "arc_gauge", "ticks", "chip"}

WEIGHTS = {"thin": 0.72, "normal": 1.0, "bold": 1.34}


@dataclass
class Geom:
    body: QPainterPath                      # silhueta preenchível
    route: QPainterPath | None = None       # linha de centro (cometa/progress)
    axis: str = "v"                         # 'v' | 'h'
    stroke_w: float = 10.0                  # espessura usada no modo progress
    prefer: str = "liquid"                  # liquid | progress
    over: Callable | None = None            # detalhes por cima
    custom: Callable | None = None          # desenho próprio (barras, pontos)
    parts: list = field(default_factory=list)   # partes que sempre enchem por região


# ── utilidades de caminho ───────────────────────────────────

def _stroke(path: QPainterPath, width: float,
            cap=Qt.RoundCap, join=Qt.RoundJoin) -> QPainterPath:
    """Converte uma linha em silhueta preenchível."""
    st = QPainterPathStroker()
    st.setWidth(width)
    st.setCapStyle(cap)
    st.setJoinStyle(join)
    return st.createStroke(path).simplified()


def _rrect(rect: QRectF, r: float) -> QPainterPath:
    path = QPainterPath()
    path.addRoundedRect(rect, r, r)
    return path


def _arc_route(rect: QRectF, start_deg: float, span_deg: float) -> QPainterPath:
    path = QPainterPath()
    path.arcMoveTo(rect, start_deg)
    path.arcTo(rect, start_deg, span_deg)
    return path


def sails() -> tuple[QPainterPath, QPainterPath]:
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


def _sails_body() -> QPainterPath:
    left, right = sails()
    return left.united(right)


def _poly(points: list[tuple[float, float]]) -> QPainterPath:
    path = QPainterPath(QPointF(*points[0]))
    for pt in points[1:]:
        path.lineTo(QPointF(*pt))
    path.closeSubpath()
    return path


def _hexagon(cx: float, cy: float, r: float) -> QPainterPath:
    pts = [(cx + r * math.cos(math.radians(a - 90)),
            cy + r * math.sin(math.radians(a - 90))) for a in range(0, 360, 60)]
    return _poly(pts)


def _shield_path() -> QPainterPath:
    path = QPainterPath(QPointF(50, 8))
    path.lineTo(88, 22)
    path.cubicTo(88, 62, 74, 82, 50, 94)
    path.cubicTo(26, 82, 12, 62, 12, 22)
    path.closeSubpath()
    return path


def draw_number(p: QPainter, rect: QRectF, level: int, color: QColor,
                filled_frac: float, size: int, px: int = 40) -> None:
    """Número legível: vazado quando o preenchimento já cobriu a área."""
    if size < 30:
        return
    txt = str(level)
    font = QFont()
    font.setPixelSize(px if len(txt) < 3 else int(px * 0.74))
    font.setBold(True)
    p.setFont(font)
    # o texto fica no meio; se o preenchimento passou dali, escurece
    covered = filled_frac > 1.0 - (rect.center().y() / 100.0) - 0.04
    p.setPen(QPen(QColor("#101014") if covered else color))
    p.drawText(rect, Qt.AlignCenter, txt)


# ── estilos ─────────────────────────────────────────────────

def _g_headset(w: float) -> Geom:
    band_rect = QRectF(16, 12, 68, 68)
    band = _arc_route(band_rect, 180, -180)
    body = _stroke(band, 9 * w)
    cups = _rrect(QRectF(8, 52, 22, 38), 8).united(_rrect(QRectF(70, 52, 22, 38), 8))
    return Geom(body=body.united(cups), route=band, stroke_w=9 * w)


def _g_headset_solid(w: float) -> Geom:
    band_rect = QRectF(14, 14, 72, 68)
    band = _arc_route(band_rect, 180, -180)
    body = _stroke(band, 13 * w)
    cups = _rrect(QRectF(4, 48, 26, 44), 11).united(_rrect(QRectF(70, 48, 26, 44), 11))
    return Geom(body=body.united(cups), route=band, stroke_w=13 * w)


def _g_void(w: float) -> Geom:
    band_rect = QRectF(16, 12, 68, 68)
    band = _arc_route(band_rect, 180, -180)
    body = _stroke(band, 9 * w)
    cups = _rrect(QRectF(6, 50, 26, 42), 9).united(_rrect(QRectF(68, 50, 26, 42), 9))

    def over(p: QPainter, level: int, color: QColor, frac: float, size: int) -> None:
        p.save()
        p.translate(81, 71)
        p.scale(0.22, 0.22)
        p.translate(-50, -55)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#101014") if frac > 0.28 else color)
        p.drawPath(_sails_body())
        p.restore()

    return Geom(body=body.united(cups), route=band, stroke_w=9 * w, over=over)


def _g_boom(w: float) -> Geom:
    band_rect = QRectF(18, 10, 64, 64)
    band = _arc_route(band_rect, 180, -180)
    body = _stroke(band, 9 * w)
    cups = _rrect(QRectF(8, 48, 22, 38), 8).united(_rrect(QRectF(70, 48, 22, 38), 8))
    mic = QPainterPath(QPointF(16, 78))
    mic.quadTo(22, 96, 46, 92)
    boom = _stroke(mic, 6 * w)
    tip = QPainterPath()
    tip.addEllipse(QPointF(48, 91), 6 * w, 6 * w)
    return Geom(body=body.united(cups).united(boom).united(tip),
                route=band, stroke_w=9 * w)


def _g_corsair(w: float) -> Geom:
    return Geom(body=_sails_body(), axis="v")


def _g_corsair_badge(w: float) -> Geom:
    body = _rrect(QRectF(8, 8, 84, 84), 20)

    def over(p: QPainter, level: int, color: QColor, frac: float, size: int) -> None:
        p.save()
        p.translate(50, 52)
        p.scale(0.6, 0.6)
        p.translate(-50, -50)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#101014") if frac > 0.5 else color)
        p.drawPath(_sails_body())
        p.restore()

    return Geom(body=body, over=over)


def _g_corsair_ring(w: float) -> Geom:
    rect = QRectF(9, 9, 82, 82)
    route = _arc_route(rect, 225, -270)

    def over(p: QPainter, level: int, color: QColor, frac: float, size: int) -> None:
        p.save()
        p.translate(50, 54)
        p.scale(0.48, 0.48)
        p.translate(-50, -50)
        p.setPen(Qt.NoPen)
        p.setBrush(color)
        p.drawPath(_sails_body())
        p.restore()

    return Geom(body=_stroke(route, 9 * w), route=route, stroke_w=9 * w,
                prefer="progress", over=over)


def _g_corsair_shield(w: float) -> Geom:
    body = _shield_path()

    def over(p: QPainter, level: int, color: QColor, frac: float, size: int) -> None:
        p.save()
        p.translate(50, 52)
        p.scale(0.5, 0.5)
        p.translate(-50, -50)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#101014") if frac > 0.5 else color)
        p.drawPath(_sails_body())
        p.restore()

    return Geom(body=body, over=over)


def _g_battery(w: float) -> Geom:
    shell = _rrect(QRectF(8, 30, 74, 40), 9)
    inner = _rrect(QRectF(8 + 6 * w, 30 + 6 * w, 74 - 12 * w, 40 - 12 * w), 4)
    nub = _rrect(QRectF(83, 41, 9, 18), 3)
    body = _rrect(QRectF(14, 36, 62, 28), 5)
    return Geom(body=body, axis="h",
                parts=[("frame", shell.subtracted(inner).united(nub))])


def _g_battery_vert(w: float) -> Geom:
    shell = _rrect(QRectF(30, 14, 40, 76), 9)
    inner = _rrect(QRectF(30 + 6 * w, 14 + 6 * w, 40 - 12 * w, 76 - 12 * w), 4)
    nub = _rrect(QRectF(41, 5, 18, 9), 3)
    body = _rrect(QRectF(36, 20, 28, 64), 5)
    return Geom(body=body, axis="v",
                parts=[("frame", shell.subtracted(inner).united(nub))])


def _g_bolt_battery(w: float) -> Geom:
    shell = _rrect(QRectF(8, 28, 74, 44), 10)
    inner = _rrect(QRectF(8 + 6 * w, 28 + 6 * w, 74 - 12 * w, 44 - 12 * w), 5)
    nub = _rrect(QRectF(83, 40, 9, 20), 3)
    bolt = _poly([(52, 33), (33, 55), (44, 55), (39, 71), (58, 47), (47, 47)])
    body = _rrect(QRectF(14, 34, 62, 32), 6).subtracted(
        _stroke(bolt, 6).united(bolt))
    return Geom(body=body, axis="h",
                parts=[("frame", shell.subtracted(inner).united(nub))])


def _g_ring(w: float) -> Geom:
    rect = QRectF(14, 14, 72, 72)
    route = _arc_route(rect, 225, -270)

    def over(p: QPainter, level: int, color: QColor, frac: float, size: int) -> None:
        draw_number(p, QRectF(14, 26, 72, 48), level, color, 0.0, size, 36)

    return Geom(body=_stroke(route, 11 * w), route=route, stroke_w=11 * w,
                prefer="progress", over=over)


def _g_dual_ring(w: float) -> Geom:
    outer = QRectF(10, 10, 80, 80)
    inner = QRectF(24, 24, 52, 52)
    route = _arc_route(outer, 225, -270)
    ring2 = _stroke(_arc_route(inner, 225, -270), 4 * w)

    def over(p: QPainter, level: int, color: QColor, frac: float, size: int) -> None:
        draw_number(p, QRectF(24, 32, 52, 40), level, color, 0.0, size, 30)

    return Geom(body=_stroke(route, 9 * w), route=route, stroke_w=9 * w,
                prefer="progress", over=over, parts=[("frame", ring2)])


def _g_arc_gauge(w: float) -> Geom:
    rect = QRectF(10, 18, 80, 80)
    route = _arc_route(rect, 200, -220)

    def over(p: QPainter, level: int, color: QColor, frac: float, size: int) -> None:
        draw_number(p, QRectF(20, 40, 60, 34), level, color, 0.0, size, 30)

    return Geom(body=_stroke(route, 13 * w), route=route, stroke_w=13 * w,
                prefer="progress", over=over)


def _bar_rects() -> list[QRectF]:
    return [QRectF(11 + i * 17, 92 - (24 + i * 14), 12, 24 + i * 14)
            for i in range(5)]


def _g_bars(w: float) -> Geom:
    rects = _bar_rects()
    body = QPainterPath()
    for r in rects:
        body = body.united(_rrect(r, 3))

    def custom(p: QPainter, level: int, color: QColor, dim: QColor,
               frac: float, size: int) -> None:
        lit = frac * len(rects)
        p.setPen(Qt.NoPen)
        for i, r in enumerate(rects):
            p.setBrush(dim)
            p.drawRoundedRect(r, 3, 3)
            take = max(0.0, min(1.0, lit - i))
            if take > 0:
                h = r.height() * take
                p.setBrush(color)
                p.drawRoundedRect(QRectF(r.x(), r.bottom() - h, r.width(), h), 3, 3)

    return Geom(body=body, custom=custom)


def _dot_points() -> list[QPointF]:
    return [QPointF(50 + 34 * math.cos(math.radians(-90 + i * 72)),
                    50 + 34 * math.sin(math.radians(-90 + i * 72)))
            for i in range(5)]


def _g_dots(w: float) -> Geom:
    pts = _dot_points()
    r = 11 * w
    body = QPainterPath()
    for pt in pts:
        d = QPainterPath()
        d.addEllipse(pt, r, r)
        body = body.united(d)

    def custom(p: QPainter, level: int, color: QColor, dim: QColor,
               frac: float, size: int) -> None:
        lit = frac * len(pts)
        p.setPen(Qt.NoPen)
        for i, pt in enumerate(pts):
            take = max(0.0, min(1.0, lit - i))
            p.setBrush(dim)
            p.drawEllipse(pt, r, r)
            if take > 0:
                c = QColor(color)
                c.setAlphaF(c.alphaF() * (0.35 + 0.65 * take))
                p.setBrush(c)
                p.drawEllipse(pt, r * (0.55 + 0.45 * take), r * (0.55 + 0.45 * take))

    return Geom(body=body, custom=custom)


def _tick_paths(w: float) -> list[QPainterPath]:
    out = []
    n = 12
    for i in range(n):
        a = math.radians(-215 + i * (250 / (n - 1)))
        c, s = math.cos(a), math.sin(a)
        p1 = QPointF(50 + 29 * c, 50 + 29 * s)
        p2 = QPointF(50 + 43 * c, 50 + 43 * s)
        line = QPainterPath(p1)
        line.lineTo(p2)
        out.append(_stroke(line, 8 * w))
    return out


def _g_ticks(w: float) -> Geom:
    ticks = _tick_paths(w)
    body = QPainterPath()
    for t in ticks:
        body = body.united(t)

    def custom(p: QPainter, level: int, color: QColor, dim: QColor,
               frac: float, size: int) -> None:
        lit = frac * len(ticks)
        p.setPen(Qt.NoPen)
        for i, t in enumerate(ticks):
            take = max(0.0, min(1.0, lit - i))
            if take <= 0:
                p.setBrush(dim)
            else:
                c = QColor(color)
                c.setAlphaF(c.alphaF() * (0.4 + 0.6 * take))
                p.setBrush(c)
            p.drawPath(t)

    def over(p: QPainter, level: int, color: QColor, frac: float, size: int) -> None:
        draw_number(p, QRectF(25, 32, 50, 38), level, color, 0.0, size, 30)

    return Geom(body=body, custom=custom, over=over)


def _g_capsule(w: float) -> Geom:
    outer = QRectF(32, 8, 36, 84)
    body = _rrect(QRectF(38, 14, 24, 72), 12)
    frame = _rrect(outer, 18).subtracted(_rrect(
        QRectF(32 + 5 * w, 8 + 5 * w, 36 - 10 * w, 84 - 10 * w), 14))
    return Geom(body=body, parts=[("frame", frame)])


def _g_hex(w: float) -> Geom:
    body = _hexagon(50, 50, 38)
    frame = _hexagon(50, 50, 45).subtracted(_hexagon(50, 50, 45 - 6 * w))

    def over(p: QPainter, level: int, color: QColor, frac: float, size: int) -> None:
        draw_number(p, QRectF(20, 32, 60, 36), level, color, frac, size, 34)

    return Geom(body=body, parts=[("frame", frame)], over=over)


def _g_shield(w: float) -> Geom:
    body = _shield_path()

    def over(p: QPainter, level: int, color: QColor, frac: float, size: int) -> None:
        draw_number(p, QRectF(20, 34, 60, 36), level, color, frac, size, 32)

    return Geom(body=body, over=over)


def _g_droplet(w: float) -> Geom:
    body = QPainterPath()
    body.addEllipse(QPointF(50, 52), 36, 36)
    ring = QPainterPath()
    ring.addEllipse(QPointF(50, 52), 44, 44)
    hole = QPainterPath()
    hole.addEllipse(QPointF(50, 52), 44 - 6 * w, 44 - 6 * w)

    def over(p: QPainter, level: int, color: QColor, frac: float, size: int) -> None:
        draw_number(p, QRectF(20, 34, 60, 36), level, color, frac, size, 34)

    return Geom(body=body, parts=[("frame", ring.subtracted(hole))], over=over)


def _g_badge(w: float) -> Geom:
    body = _rrect(QRectF(6, 18, 88, 60), 16)
    under_bg = _rrect(QRectF(10, 84, 80, 8), 4)

    def over(p: QPainter, level: int, color: QColor, frac: float, size: int) -> None:
        rect = QRectF(6, 18, 88, 60)
        draw_number(p, rect, level, color, frac, size, 44)
        # sublinhado marcando o nível real mesmo durante a animação
        p.setPen(Qt.NoPen)
        p.setBrush(color)
        p.drawRoundedRect(QRectF(10, 84, max(5.0, 80 * frac), 8), 4, 4)

    return Geom(body=body, over=over, parts=[("frame_dim", under_bg)])


def _g_chip(w: float) -> Geom:
    body = _rrect(QRectF(18, 22, 64, 56), 8)
    frame = _rrect(QRectF(12, 16, 76, 68), 12).subtracted(
        _rrect(QRectF(12 + 5 * w, 16 + 5 * w, 76 - 10 * w, 68 - 10 * w), 8))
    pins = QPainterPath()
    for x in (26, 46, 66):
        pins = pins.united(_rrect(QRectF(x, 84, 12, 8), 3))
        pins = pins.united(_rrect(QRectF(x, 8, 12, 8), 3))

    def over(p: QPainter, level: int, color: QColor, frac: float, size: int) -> None:
        draw_number(p, QRectF(18, 24, 64, 52), level, color, frac, size, 32)

    return Geom(body=body, over=over, parts=[("frame", frame.united(pins))])


_BUILDERS = {
    "headset": _g_headset,
    "headset_solid": _g_headset_solid,
    "void": _g_void,
    "boom": _g_boom,
    "corsair": _g_corsair,
    "corsair_badge": _g_corsair_badge,
    "corsair_ring": _g_corsair_ring,
    "corsair_shield": _g_corsair_shield,
    "battery": _g_battery,
    "battery_vert": _g_battery_vert,
    "bolt_battery": _g_bolt_battery,
    "ring": _g_ring,
    "dual_ring": _g_dual_ring,
    "arc_gauge": _g_arc_gauge,
    "bars": _g_bars,
    "dots": _g_dots,
    "ticks": _g_ticks,
    "capsule": _g_capsule,
    "hex": _g_hex,
    "shield": _g_shield,
    "droplet": _g_droplet,
    "badge": _g_badge,
    "chip": _g_chip,
}


@lru_cache(maxsize=128)
def geometry(style: str, weight: str = "normal") -> Geom:
    """Geometria do estilo. Cacheada: não depende do nível nem da fase."""
    build = _BUILDERS.get(style, _g_headset)
    return build(WEIGHTS.get(weight, 1.0))
