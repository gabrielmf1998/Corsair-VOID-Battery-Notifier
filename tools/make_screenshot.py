#!/usr/bin/env python3
"""
Tira o retrato da janela de preferências pro README, sem precisar de sessão
gráfica: renderiza offscreen com uma paleta escura tipo Breeze Dark.

    QT_QPA_PLATFORM=offscreen python3 tools/make_screenshot.py [tab]
"""
import os
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, ROOT)

from PySide6.QtGui import QColor, QPalette                  # noqa: E402
from PySide6.QtWidgets import QApplication, QTabWidget      # noqa: E402

DARK = {
    QPalette.Window: "#2a2a2e", QPalette.WindowText: "#e6e6ea",
    QPalette.Base: "#1f1f23", QPalette.AlternateBase: "#26262b",
    QPalette.Text: "#e6e6ea", QPalette.Button: "#333338",
    QPalette.ButtonText: "#e6e6ea", QPalette.Highlight: "#3daee9",
    QPalette.HighlightedText: "#101014", QPalette.Mid: "#8a8a95",
    QPalette.ToolTipBase: "#2a2a2e", QPalette.ToolTipText: "#e6e6ea",
}


def main() -> None:
    app = QApplication([])
    pal = QPalette()
    for role, colour in DARK.items():
        pal.setColor(role, QColor(colour))
    app.setPalette(pal)

    from voidtray import prefs
    from voidtray.battery import BatteryMonitor
    from voidtray.config import Config

    reading = BatteryMonitor().read()
    with tempfile.NamedTemporaryFile(suffix=".conf") as tmp:
        cfg = Config(tmp.name)     # padrões limpos, não a configuração da máquina
    dialog = prefs.Preferences(cfg, lambda: reading, None)
    # o preview "live" depende do headset estar ligado; para o retrato do
    # README vale mais um estado fixo, que sai igual em qualquer máquina
    dialog.state_combo.setCurrentIndex(3)      # Charging
    dialog.level_slider.setValue(62)
    dialog.show()
    app.processEvents()

    tabs = dialog.findChildren(QTabWidget)[0]
    wanted = sys.argv[1].lower() if len(sys.argv) > 1 else "icon"
    for i in range(tabs.count()):
        if tabs.tabText(i).lower() == wanted:
            tabs.setCurrentIndex(i)
    for _ in range(8):
        dialog._tick()
        app.processEvents()
    out = os.path.join(ROOT, "assets", "preferences.png")
    dialog.grab().save(out)
    print("wrote", out)


if __name__ == "__main__":
    main()
