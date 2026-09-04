#!/usr/bin/env python3
"""
Vitrine dos efeitos de espetáculo (arco-íris e glitch), uma linha por efeito e
uma coluna por fase — é a imagem do README.

    QT_QPA_PLATFORM=offscreen python3 tools/showcase.py [estilo]
"""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, ROOT)

from PySide6.QtCore import QRectF, Qt                     # noqa: E402
from PySide6.QtGui import QColor, QFont, QImage, QPainter  # noqa: E402
from PySide6.QtWidgets import QApplication                 # noqa: E402

from voidtray import effects, icons                        # noqa: E402

CELL, PAD, LABEL_W, FRAMES = 72, 8, 168, 8


def main() -> None:
    QApplication.instance() or QApplication([])
    style = sys.argv[1] if len(sys.argv) > 1 else "void"
    keys = effects.SHOWOFF
    w = LABEL_W + FRAMES * (CELL + PAD) + PAD
    h = 40 + len(keys) * (CELL + PAD) + PAD
    img = QImage(w, h, QImage.Format_ARGB32)
    img.fill(QColor("#1b1b20"))
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.TextAntialiasing)
    f = QFont("sans"); f.setPixelSize(13); p.setFont(f)
    p.setPen(QColor("#c9c9d4"))
    p.drawText(QRectF(PAD, 10, LABEL_W - 16, 20), Qt.AlignRight,
               f"{style} · charging · 55%")
    for i in range(FRAMES):
        p.drawText(QRectF(LABEL_W + i * (CELL + PAD), 10, CELL, 20),
                   Qt.AlignCenter, f".{int(i / FRAMES * 100):02d}")
    look = icons.Look(style=style, scheme="level", glow=55)
    for r, key in enumerate(keys):
        y = 40 + r * (CELL + PAD)
        p.setPen(QColor("#9a9aa6"))
        p.drawText(QRectF(PAD, y + CELL / 2 - 10, LABEL_W - 16, 20),
                   Qt.AlignRight | Qt.AlignVCenter, effects.EFFECTS[key].label)
        for c in range(FRAMES):
            pm = icons.render(CELL, look, 55, "charging", True, key, c / FRAMES)
            p.drawPixmap(LABEL_W + c * (CELL + PAD), int(y), pm)
    p.end()
    out = os.path.join(ROOT, "assets", "effects.png")
    img.save(out)
    print("wrote", out)


if __name__ == "__main__":
    main()
