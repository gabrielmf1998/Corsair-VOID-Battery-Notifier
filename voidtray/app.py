"""Bandeja que monitora a bateria do headset Corsair VOID."""

from __future__ import annotations

import subprocess
import time

from PySide6.QtCore import QTimer
from PySide6.QtGui import QAction, QActionGroup, QGuiApplication
from PySide6.QtWidgets import QApplication, QMenu, QMessageBox, QSystemTrayIcon

from . import __version__, effects, eta, icons, prefs, shapes, sounds, updates
from .battery import BatteryMonitor, Reading
from .config import Config

APP_NAME = "VOID Battery"
# a instalação por pacote usa o primeiro; a instalação por fonte antiga, o segundo
UNITS = ("corsair-void-notifier.service", "void-tray.service")
DAY = 86400


class Tray(QSystemTrayIcon):
    def __init__(self) -> None:
        super().__init__()
        self.cfg = Config()
        self.monitor = BatteryMonitor()
        self.estimator = eta.Estimator()
        self.player = sounds.Player(self.cfg["snd_volume"])
        self.reading = Reading()
        self.eta = eta.Estimate()
        self.phase = 0.0
        self.dialog: prefs.Preferences | None = None
        self.pending_update = None

        # memória dos avisos, pra não repetir a cada leitura
        self._warned_at_level: int | None = None
        self._warned_time = 0.0
        self._was_present: bool | None = None
        self._was_status = ""
        self._full_since = 0.0

        self.checker = updates.Checker(self)
        self.checker.finished.connect(self._update_result)

        self._build_menu()
        self.activated.connect(self._on_activated)
        self.messageClicked.connect(self._on_message_clicked)
        self.cfg.changed.connect(self._on_config_changed)

        self.poll_timer = QTimer(self)
        self.poll_timer.timeout.connect(self.refresh)
        self.poll_timer.start(self.cfg["poll_s"] * 1000)

        self.anim_timer = QTimer(self)
        self.anim_timer.timeout.connect(self._tick)

        self.refresh()
        self.show()

        if self.cfg["update_auto"]:
            QTimer.singleShot(30_000, self.auto_check_updates)

    # ── aparência ───────────────────────────────────────────
    def look(self) -> icons.Look:
        c = self.cfg
        return icons.Look(style=c["style"], scheme=c["scheme"],
                          custom=c["custom_color"], glow=c["glow"],
                          weight=c["weight"], show_number=c["show_number"],
                          low_at=c.low_at, crit_at=c.crit_at)

    def current_effect(self) -> str:
        """Qual animação vale agora. A ordem aqui é a prioridade dos estados."""
        c = self.cfg
        r = self.reading
        if not c["anim"] or not r.present:
            return "none"
        if self.is_full(r):
            limit = c["full_seconds"]
            if limit and self._full_since and time.time() - self._full_since > limit:
                return c["fx_idle"]
            return c["fx_full"]
        if r.status == "charging":
            return c["fx_charging"]
        if r.held:
            # valor segurado: não pode disparar alarme visual sobre número falso
            return c["fx_idle"]
        if r.level <= c.crit_at:
            return c["fx_critical"]
        if r.level <= c.low_at:
            return c["fx_low"]
        return c["fx_idle"]

    def is_full(self, r: Reading) -> bool:
        if not r.present:
            return False
        return r.status == "full" or (not r.held and r.level >= self.cfg["full_at"])

    # ── menu ────────────────────────────────────────────────
    def _build_menu(self) -> None:
        self.menu = QMenu()

        self.header = QAction("…", self.menu)
        self.header.setEnabled(False)
        self.menu.addAction(self.header)
        self.subheader = QAction("", self.menu)
        self.subheader.setEnabled(False)
        self.menu.addAction(self.subheader)
        self.eta_line = QAction("", self.menu)
        self.eta_line.setEnabled(False)
        self.menu.addAction(self.eta_line)
        self.menu.addSeparator()

        act_prefs = QAction("Preferences…", self.menu)
        act_prefs.triggered.connect(self.open_preferences)
        self.menu.addAction(act_prefs)

        icon_menu = self.menu.addMenu("Icon")
        self.icon_group = QActionGroup(icon_menu)
        self.icon_group.setExclusive(True)
        for key, label in shapes.STYLES.items():
            act = QAction(label, icon_menu, checkable=True)
            act.setChecked(key == self.cfg["style"])
            act.setData(key)
            act.triggered.connect(lambda _=False, k=key: self._set("style", k))
            self.icon_group.addAction(act)
            icon_menu.addAction(act)

        colour_menu = self.menu.addMenu("Colour")
        self.colour_group = QActionGroup(colour_menu)
        self.colour_group.setExclusive(True)
        for key, (label, _kind, _c) in icons.SCHEMES.items():
            if key == "custom":
                continue
            act = QAction(label, colour_menu, checkable=True)
            act.setChecked(key == self.cfg["scheme"])
            act.setData(key)
            act.triggered.connect(lambda _=False, k=key: self._set("scheme", k))
            self.colour_group.addAction(act)
            colour_menu.addAction(act)

        self.act_anim = QAction("Animation", self.menu, checkable=True)
        self.act_anim.setChecked(self.cfg["anim"])
        self.act_anim.triggered.connect(lambda v: self._set("anim", v))
        self.menu.addAction(self.act_anim)

        self.act_notify = QAction("Notifications", self.menu, checkable=True)
        self.act_notify.setChecked(self.cfg["notify"])
        self.act_notify.triggered.connect(lambda v: self._set("notify", v))
        self.menu.addAction(self.act_notify)

        self.menu.addSeparator()
        act_update = QAction("Check for updates…", self.menu)
        act_update.triggered.connect(self.manual_check_updates)
        self.menu.addAction(act_update)
        act_why = QAction('Why the "~"?', self.menu)
        act_why.triggered.connect(self.explain)
        self.menu.addAction(act_why)
        act_diag = QAction("Copy diagnostics", self.menu)
        act_diag.triggered.connect(self.copy_diagnostics)
        self.menu.addAction(act_diag)

        self.menu.addSeparator()
        self.act_boot = QAction("Start at login", self.menu, checkable=True)
        self.act_boot.setChecked(self.autostart_enabled())
        self.act_boot.triggered.connect(self._toggle_autostart)
        self.menu.addAction(self.act_boot)

        act_quit = QAction("Quit", self.menu)
        act_quit.triggered.connect(QApplication.quit)
        self.menu.addAction(act_quit)

        self.setContextMenu(self.menu)

    def _sync_menu(self) -> None:
        for act in self.icon_group.actions():
            act.setChecked(act.data() == self.cfg["style"])
        for act in self.colour_group.actions():
            act.setChecked(act.data() == self.cfg["scheme"])
        self.act_anim.setChecked(self.cfg["anim"])
        self.act_notify.setChecked(self.cfg["notify"])

    def _set(self, key: str, value) -> None:
        self.cfg[key] = value

    def _on_config_changed(self, key: str) -> None:
        if key in ("poll_s", "*"):
            self.poll_timer.setInterval(self.cfg["poll_s"] * 1000)
        if key in ("snd_volume", "*"):
            self.player.set_volume(self.cfg["snd_volume"])
        self._sync_menu()
        self.refresh()

    def _on_activated(self, reason) -> None:
        if reason == QSystemTrayIcon.DoubleClick:
            self.open_preferences()
            return
        if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.MiddleClick):
            self.refresh()
            geo = self.geometry()
            self.menu.popup(geo.bottomLeft() if geo.isValid()
                            else QGuiApplication.primaryScreen()
                            .availableGeometry().center())

    # ── ciclo ───────────────────────────────────────────────
    def refresh(self) -> None:
        self.reading = self.monitor.read()
        self.estimator.update(self.reading)
        # calculada uma vez por leitura, não a cada quadro da animação
        self.eta = self.estimator.estimate(self.reading)
        self._track_transitions()
        self._update_visual()
        self._maybe_alert()

        fx = self.current_effect()
        want = self.cfg["anim"] and not effects.is_static(fx)
        interval = max(8, int(1000 / max(1, self.cfg["fps"])))
        if want:
            if not self.anim_timer.isActive() or self.anim_timer.interval() != interval:
                self.anim_timer.start(interval)
        elif self.anim_timer.isActive():
            self.anim_timer.stop()
            self.phase = 0.0
            self._update_visual()

    def _tick(self) -> None:
        # a fase avança por segundo, não por quadro: mudar o fps muda a fluidez,
        # não a velocidade da animação
        step = self.cfg["speed"] / 100.0 * 0.9 / max(1, self.cfg["fps"])
        self.phase = (self.phase + step) % 1.0
        self._update_visual()
        if self.cfg["full_seconds"] and self._full_since:
            if effects.is_static(self.current_effect()):
                self.refresh()

    def _update_visual(self) -> None:
        r = self.reading
        fx = self.current_effect()
        self.setIcon(icons.make_icon(self.look(), r.level, r.status, r.present,
                                     fx, self.phase,
                                     animating=self.anim_timer.isActive()))
        if r.present:
            title = (r.model.replace("CORSAIR ", "")
                     .replace(" Wireless Gaming Dongle", ""))
            self.header.setText(f"{title} — {r.label}")
            state = r.status_en
            if self.is_full(r) and r.status != "full":
                state = "fully charged"
            self.subheader.setText(state + ("   ·   held value" if r.held else ""))
            tip = [title, f"Battery: {r.label}", f"State: {state}"]
            if r.held:
                tip.append(f"Raw driver reading: {r.raw}% "
                           "(discarded — it is voltage based)")
            self._update_eta_line(tip)
            self.setToolTip("\n".join(tip))
        else:
            self.header.setText("Headset disconnected")
            self.subheader.setText("dongle unplugged or headset powered off")
            self.eta_line.setVisible(False)
            self.setToolTip("Headset disconnected")

    def _update_eta_line(self, tip: list[str]) -> None:
        """Linha do tempo restante — some quando o usuário desliga a opção."""
        if not self.cfg["eta"]:
            self.eta_line.setVisible(False)
            return
        self.eta_line.setVisible(True)
        e = self.eta
        if e.ok:
            self.eta_line.setText(e.text.capitalize())
            tip.append(e.text.capitalize())
            if e.kind == "empty" and e.rate:
                tip.append(f"Measured drain: {e.rate:.1f} %/h — "
                           f"{int(e.drop)}% lost over {eta.human(e.observed)} "
                           "watched")
            elif e.kind == "full" and e.rate:
                tip.append(f"Measured charge: {e.rate:.1f} %/h, from "
                           f"{e.learned} timed charge(s)")
        else:
            self.eta_line.setText("Time left: measuring…")
            self.eta_line.setToolTip(e.pending)
            if e.pending:
                tip.append(f"Time left: {e.pending}")

    # ── avisos e sons ───────────────────────────────────────
    def _track_transitions(self) -> None:
        """Marca quando entrou em 'cheio', pra animação de carga completa expirar."""
        if self.is_full(self.reading):
            if not self._full_since:
                self._full_since = time.time()
        else:
            self._full_since = 0.0

    def _maybe_alert(self) -> None:
        c = self.cfg
        r = self.reading
        now = time.time()

        if self._was_present is not None and r.present != self._was_present:
            if r.present:
                self.notify(APP_NAME, "Headset connected", "conn")
                self.play_sound(c["snd_conn"] if c["snd_conn_on"] else "")
            else:
                self.notify(APP_NAME, "Headset disconnected", "conn")
                self.play_sound(c["snd_disc"] if c["snd_disc_on"] else "")
        self._was_present = r.present

        if not r.present:
            self._was_status = ""
            self._warned_at_level = None
            return

        if r.status == "charging" and self._was_status not in ("charging", ""):
            self.play_sound(c["snd_charge"] if c["snd_charge_on"] else "")

        was_full = self._was_status == "full"
        self._was_status = "full" if self.is_full(r) else r.status

        if self.is_full(r):
            if not was_full:
                self.notify(f"{APP_NAME} — {r.level}%",
                            "Headset fully charged.", "full")
                self.play_sound(c["snd_full"] if c["snd_full_on"] else "")
            self._warned_at_level = None
            return

        # valor segurado não dispara aviso: seria alarme sobre número falso
        if r.held or r.status == "charging":
            self._warned_at_level = None
            return

        critical = r.level <= c.crit_at
        low = r.level <= c.low_at
        if not low:
            self._warned_at_level = None
            return

        level_band = c.crit_at if critical else c.low_at
        repeat = c["repeat_min"] * 60
        due = (self._warned_at_level is None
               or level_band < self._warned_at_level
               or (repeat and now - self._warned_time >= repeat))
        if not due:
            return

        self._warned_at_level = level_band
        self._warned_time = now
        left = (f" About {self.eta.text}."
                if c["eta"] and self.eta.ok and self.eta.kind == "empty" else "")
        if critical:
            self.notify(f"{APP_NAME} — {r.level}%",
                        "Battery critical, charge it now." + left, "crit")
            self.play_sound(c["snd_crit"] if c["snd_crit_on"] else "")
        else:
            self.notify(f"{APP_NAME} — {r.level}%", "Battery low." + left, "low")
            self.play_sound(c["snd_low"] if c["snd_low_on"] else "")

    def notify(self, title: str, body: str, kind: str = "", force: bool = False) -> None:
        c = self.cfg
        if not force:
            if not c["notify"]:
                return
            gate = {"low": "notify_low", "crit": "notify_crit",
                    "full": "notify_full", "conn": "notify_conn"}.get(kind)
            if gate and not c[gate]:
                return
        r = self.reading
        icon = icons.make_icon(self.look(), r.level, r.status, r.present,
                               "none", 0.0)
        self.showMessage(title, body, icon, c["notify_ms"])

    def play_sound(self, value: str, force: bool = False) -> None:
        if not value and not force:
            return
        self.player.play(value)

    # ── autostart ───────────────────────────────────────────
    @staticmethod
    def _unit_name() -> str | None:
        for unit in UNITS:
            try:
                out = subprocess.run(["systemctl", "--user", "is-enabled", unit],
                                     capture_output=True, text=True, timeout=4)
            except (OSError, subprocess.SubprocessError):
                return None
            if out.stdout.strip() in ("enabled", "disabled", "static",
                                      "enabled-runtime"):
                return unit
        return None

    def autostart_enabled(self) -> bool:
        unit = self._unit_name()
        if unit is None:
            return False
        try:
            out = subprocess.run(["systemctl", "--user", "is-enabled", unit],
                                 capture_output=True, text=True, timeout=4)
            return out.stdout.strip() == "enabled"
        except (OSError, subprocess.SubprocessError):
            return False

    def set_autostart(self, on: bool) -> bool:
        """Devolve o estado real depois de tentar mudar."""
        unit = self._unit_name()
        if unit is None:
            return False
        try:
            subprocess.run(["systemctl", "--user",
                            "enable" if on else "disable", unit],
                           capture_output=True, timeout=8)
        except (OSError, subprocess.SubprocessError):
            pass
        return self.autostart_enabled()

    def _toggle_autostart(self, value: bool) -> None:
        ok = self.set_autostart(value)
        self.act_boot.setChecked(ok)
        if ok != value:
            self.notify(APP_NAME,
                        "Could not change autostart — the systemd user unit is "
                        "not installed.", force=True)

    # ── ações ───────────────────────────────────────────────
    def open_preferences(self) -> None:
        if self.dialog is not None and self.dialog.isVisible():
            self.dialog.raise_()
            self.dialog.activateWindow()
            return
        self.dialog = prefs.Preferences(self.cfg, lambda: self.reading, self)
        self.dialog.diagnostics_requested.connect(self.copy_diagnostics)
        self.dialog.explain_requested.connect(self.explain)
        self.dialog.finished.connect(self._dialog_closed)
        self.dialog.show()

    def _dialog_closed(self) -> None:
        self.dialog = None
        self.refresh()

    def manual_check_updates(self) -> None:
        if not self.checker.start():
            return
        self.notify(APP_NAME, "Checking GitHub for a new version…", force=True)

    def auto_check_updates(self) -> None:
        if time.time() - self.cfg["update_last"] < DAY:
            return
        self.checker.start()

    def _update_result(self, result) -> None:
        self.cfg["update_last"] = int(time.time())
        if not result.ok:
            self.notify(APP_NAME, f"Update check failed: {result.error}",
                        force=True)
            return
        if not result.newer:
            self.notify(APP_NAME,
                        f"You are on the latest version ({result.current}).",
                        force=True)
            return
        if self.cfg["update_skip"] == result.latest:
            return
        self.pending_update = result
        self.notify(f"{APP_NAME} — update available",
                    f"Version {result.latest} is out. Click to see what changed.",
                    force=True)
        if self.dialog is not None and self.dialog.isVisible():
            prefs.show_release(self.dialog, result)
            self.pending_update = None

    def _on_message_clicked(self) -> None:
        if self.pending_update is not None:
            prefs.show_release(self.dialog, self.pending_update)
            self.pending_update = None
        else:
            self.open_preferences()

    def copy_diagnostics(self) -> None:
        text = (self.monitor.diagnostics() + "\n"
                + self.estimator.summary() + "\n"
                + f"estimate       {self.eta.text or self.eta.pending}")
        QGuiApplication.clipboard().setText(text)
        self.notify(APP_NAME, "Diagnostics copied to the clipboard.", force=True)

    def explain(self) -> None:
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
    app.setApplicationVersion(__version__)
    app.setDesktopFileName("corsair-void-notifier")
    app.setQuitOnLastWindowClosed(False)

    if not QSystemTrayIcon.isSystemTrayAvailable():
        print("system tray unavailable", flush=True)
        return 1

    tray = Tray()  # noqa: F841 — precisa continuar referenciado
    return app.exec()
