#!/usr/bin/env python3
"""
Gera os PNGs de assets/ a partir do próprio renderizador — nenhum arquivo de
imagem é editado à mão neste projeto.

    QT_QPA_PLATFORM=offscreen python3 tools/make_assets.py
"""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, ROOT)

from PySide6.QtWidgets import QApplication   # noqa: E402

from voidtray import icons                   # noqa: E402
from contact_sheet import sheet              # noqa: E402

BIN = "corsair-void-notifier"


def main() -> None:
    QApplication.instance() or QApplication([])
    look = icons.Look(style="void", scheme="green", glow=0, weight="normal")
    for size in (48, 64, 128, 256):
        pm = icons.render(size, look, 100, "discharging", True, "none", 0.0)
        out = os.path.join(ROOT, "assets", f"{BIN}-{size}.png")
        pm.save(out)
        print("wrote", out)

    sheet(os.path.join(ROOT, "assets", "styles.png"), [
        ("100%",     100, "discharging", True,  "none"),
        ("62%",       62, "discharging", True,  "none"),
        ("28%",       28, "discharging", True,  "none"),
        ("charging",  62, "charging",    True,  "wave_rise"),
        ("low",       15, "discharging", True,  "breathe"),
        ("critical",   5, "discharging", True,  "flash"),
        ("full",     100, "full",        True,  "halo"),
        ("off",        0, "absent",      False, "none"),
    ], phase=0.68)


if __name__ == "__main__":
    main()
