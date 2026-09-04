#!/usr/bin/env python3
"""
Folha de contato: desenha todos os estilos em vários estados num PNG só.
Serve pra conferir o visual sem abrir a bandeja e pra gerar a imagem do README.

    QT_QPA_PLATFORM=offscreen python3 tools/contact_sheet.py out.png
"""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

from PySide6.QtCore import QRectF, Qt                     # noqa: E402
from PySide6.QtGui import QColor, QFont, QImage, QPainter  # noqa: E402
from PySide6.QtWidgets import QApplication                 # noqa: E402

from voidtray import icons, shapes                         # noqa: E402

CELL = 76
PAD = 12
LABEL_W = 150


def sheet(path, states, scheme="level", frames=1, phase=0.0):
    app = QApplication.instance() or QApplication([])
    styles = list(shapes.STYLES)
    w = LABEL_W + len(states) * (CELL + PAD) + PAD
    h = 46 + len(styles) * (CELL + PAD) + PAD
    img = QImage(w, h, QImage.Format_ARGB32_Premultiplied)
    img.fill(QColor("#1b1b20"))
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.TextAntialiasing)

    f = QFont("sans"); f.setPixelSize(13)
    p.setFont(f)
    p.setPen(QColor("#c9c9d4"))
    for i, (title, *_rest) in enumerate(states):
        x = LABEL_W + i * (CELL + PAD)
        p.drawText(QRectF(x, 14, CELL, 20), Qt.AlignCenter, title)

    for r, style in enumerate(styles):
        y = 46 + r * (CELL + PAD)
        look = icons.Look(style=style, scheme=scheme, glow=55)
        p.setPen(QColor("#9a9aa6"))
        p.drawText(QRectF(PAD, y + CELL / 2 - 10, LABEL_W - 20, 20),
                   Qt.AlignRight | Qt.AlignVCenter, style)
        for c, (_t, level, status, present, fx) in enumerate(states):
            x = LABEL_W + c * (CELL + PAD)
            pm = icons.render(CELL, look, level, status, present, fx, phase)
            p.drawPixmap(int(x), int(y), pm)
    p.end()
    img.save(path)
    print("wrote", path, img.width(), "x", img.height())


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else "/tmp/sheet.png"
    ph = float(sys.argv[2]) if len(sys.argv) > 2 else 0.35
    sheet(out, [
        ("100%",     100, "discharging", True,  "none"),
        ("62%",       62, "discharging", True,  "none"),
        ("28%",       28, "discharging", True,  "none"),
        ("charging",  62, "charging",    True,  "wave_rise"),
        ("low 15%",   15, "discharging", True,  "breathe"),
        ("crit 5%",    5, "discharging", True,  "flash"),
        ("full",     100, "full",        True,  "halo"),
        ("off",        0, "absent",      False, "none"),
    ], phase=ph)
