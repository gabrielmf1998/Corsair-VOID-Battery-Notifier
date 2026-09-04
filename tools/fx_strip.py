#!/usr/bin/env python3
"""
Tira de quadros: uma linha por efeito, uma coluna por fase da animação.
É assim que dá pra julgar o movimento sem ficar olhando a bandeja.

    QT_QPA_PLATFORM=offscreen python3 tools/fx_strip.py out.png charging ring 62
"""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from PySide6.QtCore import QRectF, Qt                     # noqa: E402
from PySide6.QtGui import QColor, QFont, QImage, QPainter  # noqa: E402
from PySide6.QtWidgets import QApplication                 # noqa: E402

from voidtray import effects, icons                        # noqa: E402

CELL, PAD, LABEL_W, FRAMES = 72, 8, 150, 8


def strip(path, event, style, level, status, scheme="level"):
    QApplication.instance() or QApplication([])
    keys = [k for k, _ in effects.options(event)]
    w = LABEL_W + FRAMES * (CELL + PAD) + PAD
    h = 40 + len(keys) * (CELL + PAD) + PAD
    img = QImage(w, h, QImage.Format_ARGB32_Premultiplied)
    img.fill(QColor("#1b1b20"))
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.TextAntialiasing)
    f = QFont("sans"); f.setPixelSize(13); p.setFont(f)
    p.setPen(QColor("#c9c9d4"))
    p.drawText(QRectF(PAD, 10, LABEL_W, 20), Qt.AlignRight,
               f"{event} · {style} · {level}%")
    for i in range(FRAMES):
        p.drawText(QRectF(LABEL_W + i * (CELL + PAD), 10, CELL, 20),
                   Qt.AlignCenter, f".{int(i / FRAMES * 100):02d}")
    look = icons.Look(style=style, scheme=scheme, glow=55)
    for r, key in enumerate(keys):
        y = 40 + r * (CELL + PAD)
        p.setPen(QColor("#9a9aa6"))
        p.drawText(QRectF(PAD, y + CELL / 2 - 10, LABEL_W - 20, 20),
                   Qt.AlignRight | Qt.AlignVCenter, key)
        for c in range(FRAMES):
            pm = icons.render(CELL, look, level, status, True, key, c / FRAMES)
            p.drawPixmap(LABEL_W + c * (CELL + PAD), int(y), pm)
    p.end()
    img.save(path)
    print("wrote", path)


if __name__ == "__main__":
    out = sys.argv[1]
    event = sys.argv[2] if len(sys.argv) > 2 else "charging"
    style = sys.argv[3] if len(sys.argv) > 3 else "headset"
    level = int(sys.argv[4]) if len(sys.argv) > 4 else 62
    status = {"charging": "charging", "full": "full"}.get(event, "discharging")
    strip(out, event, style, level, status)
