"""Bandeja que monitora a bateria do headset Corsair VOID. Só isso, e offline."""

from __future__ import annotations

import subprocess

from PySide6.QtCore import QSettings, QTimer
from PySide6.QtGui import QAction, QActionGroup, QGuiApplication
from PySide6.QtWidgets import QApplication, QMenu, QMessageBox, QSystemTrayIcon

from . import icons, sounds
from .battery import BatteryMonitor, Reading

POLL_MS = 8000        # o driver atualiza devagar; 8s é de sobra
FRAME_MS = 70         # só roda quando há animação
WARN_LEVELS = (20, 10, 5)
CRITICAL_AT = 10      # daqui pra baixo, além do aviso, toca som
UNIT = "corsair-void-notifier.service"

APP_NAME = "VOID Battery"


class Tray(QSystemTrayIcon):
    def __init__(self) -> None:
        super().__init__()
        self.settings = QSettings("void-tray", "void-tray")
        self.monitor = BatteryMonitor()
        self.player = sounds.Player()
        self.reading = Reading()
        self.phase = 0.0
        self._warned: int | None = None
        self._was_present: bool | None = None
        self._was_full = False

        self._build_menu()
        self.activated.connect(self._on_activated)

        self.poll_timer = QTimer(self)
        self.poll_timer.timeout.connect(self.refresh)
        self.poll_timer.start(POLL_MS)

        self.anim_timer = QTimer(self)
        self.anim_timer.timeout.connect(self._tick)

        self.refresh()
        self.show()

    # ── preferências ────────────────────────────────────────
    def _get(self, key: str, default):
        value = self.settings.value(key, default)
        if isinstance(default, bool):
            return self.settings.value(key, default, type=bool)
        return value

    @property
    def style_name(self) -> str:
        s = self._get("style", "headset")
        return s if s in icons.STYLES else "headset"

    @property
    def scheme(self) -> str:
        s = self._get("scheme", "level")
        return s if s in icons.SCHEMES else "level"

    @property
    def animate(self) -> bool:
        return self._get("animate", True)

    @property
    def notify(self) -> bool:
        return self._get("notify", True)

    @property
    def snd_critical(self) -> str:
        return self._get("sound_critical", sounds.default_for("critical"))

    @property
    def snd_full(self) -> str:
        return self._get("sound_full", sounds.default_for("full"))

    # ── autostart ───────────────────────────────────────────
    @staticmethod
    def _unit_enabled() -> bool:
        try:
            out = subprocess.run(["systemctl", "--user", "is-enabled", UNIT],
                                 capture_output=True, text=True, timeout=4)
            return out.stdout.strip() == "enabled"
        except (OSError, subprocess.SubprocessError):
            return False

    def _set_autostart(self, on: bool) -> None:
        verb = "enable" if on else "disable"
        try:
            subprocess.run(["systemctl", "--user", verb, UNIT],
                           capture_output=True, timeout=8)
        except (OSError, subprocess.SubprocessError):
            pass
        ok = self._unit_enabled()
        self.act_boot.setChecked(ok)
        if ok != on:
            self._msg(APP_NAME,
                      "Could not change autostart — is the service installed?")

    # ── menu ────────────────────────────────────────────────
    def _build_menu(self) -> None:
        self.menu = QMenu()

        self.header = QAction("...", self.menu)
        self.header.setEnabled(False)
        self.menu.addAction(self.header)
        self.subheader = QAction("", self.menu)
        self.subheader.setEnabled(False)
        self.menu.addAction(self.subheader)
        self.menu.addSeparator()

        icon_menu = self.menu.addMenu("Icon")
        g_icon = QActionGroup(icon_menu)
        g_icon.setExclusive(True)
        for key, label in icons.STYLES.items():
            act = QAction(label, icon_menu, checkable=True)
            act.setChecked(key == self.style_name)
            act.triggered.connect(lambda _=False, k=key: self._set("style", k))
            g_icon.addAction(act)
            icon_menu.addAction(act)

        color_menu = self.menu.addMenu("Color")
        g_color = QActionGroup(color_menu)
        g_color.setExclusive(True)
        for key, (label, _kind, _c) in icons.SCHEMES.items():
            act = QAction(label, color_menu, checkable=True)
            act.setChecked(key == self.scheme)
            act.triggered.connect(lambda _=False, k=key: self._set("scheme", k))
            g_color.addAction(act)
            color_menu.addAction(act)

        sound_menu = self.menu.addMenu("Sounds")
        catalog = sounds.catalog()
        for kind, title, current in (
                ("sound_critical", "Critical battery", self.snd_critical),
                ("sound_full", "Fully charged", self.snd_full)):
            sub = sound_menu.addMenu(title)
            group = QActionGroup(sub)
            group.setExclusive(True)
            for label, path in catalog:
                act = QAction(label, sub, checkable=True)
                act.setChecked(path == current)
                act.triggered.connect(
                    lambda _=False, k=kind, pth=path: self._set_sound(k, pth))
                group.addAction(act)
                sub.addAction(act)
        sound_menu.addSeparator()
        a_test_c = QAction("Test critical sound", sound_menu)
        a_test_c.triggered.connect(lambda: self.player.play(self.snd_critical))
        sound_menu.addAction(a_test_c)
        a_test_f = QAction("Test full-charge sound", sound_menu)
        a_test_f.triggered.connect(lambda: self.player.play(self.snd_full))
        sound_menu.addAction(a_test_f)

        self.act_anim = QAction("Animation", self.menu, checkable=True)
        self.act_anim.setChecked(self.animate)
        self.act_anim.triggered.connect(lambda v: self._set("animate", v))
        self.menu.addAction(self.act_anim)

        self.act_notify = QAction("Low battery warnings", self.menu, checkable=True)
        self.act_notify.setChecked(self.notify)
        self.act_notify.triggered.connect(lambda v: self._set("notify", v))
        self.menu.addAction(self.act_notify)

        self.act_boot = QAction("Start at login", self.menu, checkable=True)
        self.act_boot.setChecked(self._unit_enabled())
        self.act_boot.triggered.connect(self._set_autostart)
        self.menu.addAction(self.act_boot)

        self.menu.addSeparator()
        act_why = QAction('Why the "~"?', self.menu)
        act_why.triggered.connect(self._explain)
        self.menu.addAction(act_why)
        act_diag = QAction("Copy diagnostics", self.menu)
        act_diag.triggered.connect(self._copy_diag)
        self.menu.addAction(act_diag)

        self.menu.addSeparator()
        act_quit = QAction("Quit", self.menu)
        act_quit.triggered.connect(QApplication.quit)
        self.menu.addAction(act_quit)

        self.setContextMenu(self.menu)

    def _set(self, key: str, value) -> None:
        self.settings.setValue(key, value)
        self.refresh()

    def _set_sound(self, key: str, path: str) -> None:
        self.settings.setValue(key, path)
        self.player.play(path)

    def _on_activated(self, reason) -> None:
        if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.MiddleClick):
            self.refresh()
            geo = self.geometry()
            self.menu.popup(geo.bottomLeft() if geo.isValid()
                            else QGuiApplication.primaryScreen()
                            .availableGeometry().center())

    # ── ciclo ───────────────────────────────────────────────
    def refresh(self) -> None:
        self.reading = self.monitor.read()
        self._update_visual()
        self._maybe_alert()

        want = self.animate and icons.animates(self.reading.status,
                                               self.reading.level)
        if want and not self.anim_timer.isActive():
            self.anim_timer.start(FRAME_MS)
        elif not want and self.anim_timer.isActive():
            self.anim_timer.stop()
            self.phase = 0.0
            self._update_visual()

    def _tick(self) -> None:
        self.phase = (self.phase + 0.035) % 1.0
        self._update_visual()

    def _update_visual(self) -> None:
        r = self.reading
        self.setIcon(icons.make_icon(self.style_name, r.level, r.status,
                                     self.phase, self.scheme, r.present))
        if r.present:
            title = (r.model.replace("CORSAIR ", "")
                     .replace(" Wireless Gaming Dongle", ""))
            self.header.setText(f"{title} — {r.label}")
            self.subheader.setText(
                r.status_en + ("   ·   held value" if r.held else ""))
            tip = [title, f"Battery: {r.label}", f"State: {r.status_en}"]
            if r.held:
                tip.append(f"Raw driver reading: {r.raw}% "
                           "(discarded — it is voltage based)")
            self.setToolTip("\n".join(tip))
        else:
            self.header.setText("Headset disconnected")
            self.subheader.setText("dongle unplugged or headset powered off")
            self.setToolTip("Headset disconnected")

    # ── avisos e sons ───────────────────────────────────────
    def _maybe_alert(self) -> None:
        r = self.reading

        if self._was_present is not None and r.present != self._was_present:
            if self.notify:
                self._msg(APP_NAME, "Headset connected" if r.present
                          else "Headset disconnected")
        self._was_present = r.present

        if not r.present:
            self._was_full = False
            return

        # carga completa: som uma vez, na transição
        if r.status == "full":
            if not self._was_full:
                self._was_full = True
                self.player.play(self.snd_full)
                if self.notify:
                    self._msg(f"{APP_NAME} — 100%", "Headset fully charged.")
            self._warned = None
            return
        self._was_full = False

        # valor segurado não dispara aviso: seria alarme sobre número falso
        if r.held or r.status == "charging":
            self._warned = None
            return

        for level in WARN_LEVELS:
            if r.level <= level:
                if self._warned is None or level < self._warned:
                    self._warned = level
                    if level <= CRITICAL_AT:
                        self.player.play(self.snd_critical)
                    if self.notify:
                        self._msg(f"{APP_NAME} — {r.level}%",
                                  "Battery critical, charge it now."
                                  if level <= CRITICAL_AT else "Battery low.")
                return
        self._warned = None

    def _msg(self, title: str, body: str) -> None:
        r = self.reading
        self.showMessage(title, body,
                         icons.make_icon(self.style_name, r.level, r.status,
                                         0.0, self.scheme, r.present), 6000)

    # ── ações ───────────────────────────────────────────────
    def _copy_diag(self) -> None:
        QGuiApplication.clipboard().setText(self.monitor.diagnostics())
        self._msg(APP_NAME, "Diagnostics copied to the clipboard.")

    def _explain(self) -> None:
        box = QMessageBox()
        box.setWindowTitle('Why the "~"?')
        box.setIcon(QMessageBox.Information)
        box.setText("The headset gauge is voltage based — it does not count charge.")
        box.setInformativeText(
            "Plugging in the cable raises the terminal voltage immediately, so the "
            "reading jumps: with a dead battery the driver reports around 90%.\n\n"
            "No constant offset fixes it. The kernel driver itself notes \"~54 "
            "higher than reality when charging\", but that is an average which is "
            "badly wrong at the extremes.\n\n"
            "So while charging — and for about 2 minutes afterwards, while the "
            "voltage settles — this app discards the reading and holds the last "
            "trustworthy value. The \"~\" marks exactly that: a held value, not a "
            "live reading.")
        box.exec()


def main() -> int:
    app = QApplication([])
    app.setApplicationName(APP_NAME)
    app.setDesktopFileName("corsair-void-notifier")
    app.setQuitOnLastWindowClosed(False)

    if not QSystemTrayIcon.isSystemTrayAvailable():
        print("system tray unavailable", flush=True)
        return 1

    tray = Tray()  # noqa: F841 — precisa continuar referenciado
    return app.exec()
