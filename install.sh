#!/usr/bin/env bash
# Source install, for distros without a package here. Installs per user, no root.
#   ./install.sh            install and start
#   ./install.sh --remove   remove everything
set -euo pipefail

SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP="corsair-void-notifier"
LIB="$HOME/.local/share/corsair-void-battery-notifier"
BIN="$HOME/.local/bin/$APP"
UNIT="$HOME/.config/systemd/user/$APP.service"
DESKTOP="$HOME/.local/share/applications/$APP.desktop"

say()  { printf '\033[1m==>\033[0m %s\n' "$*"; }
warn() { printf '\033[33m!!\033[0m  %s\n' "$*"; }

stop_all() {
    systemctl --user disable --now "$APP.service" 2>/dev/null || true
    # older layout, if the machine ever ran it
    systemctl --user disable --now void-tray.service 2>/dev/null || true
    local p
    for p in $(pgrep -x python3 2>/dev/null || true); do
        tr '\0' ' ' < "/proc/$p/cmdline" 2>/dev/null | grep -q voidtray && kill "$p" || true
    done
}

if [[ ${1:-} == --remove ]]; then
    say "stopping and removing"
    stop_all
    rm -rf "$LIB"; rm -f "$BIN" "$UNIT" "$DESKTOP"
    rm -f "$HOME/.local/share/void-tray" 2>/dev/null || true
    systemctl --user daemon-reload 2>/dev/null || true
    say "removed. Settings and state are kept in:"
    echo "    ~/.config/void-tray/  and  ~/.local/state/void-tray/"
    exit 0
fi

say "checking dependencies"
python3 -c "import PySide6.QtWidgets" 2>/dev/null || {
    warn "PySide6 missing. Install it first:"
    echo "    Fedora:  sudo dnf install python3-pyside6"
    echo "    Arch:    sudo pacman -S pyside6"
    exit 1; }

if ! compgen -G "/sys/class/power_supply/corsair-void-*-battery" >/dev/null; then
    warn "no Corsair VOID battery visible right now."
    warn "The app still starts and shows 'disconnected' until the dongle appears."
    warn "Battery reporting needs the hid-corsair-void driver (kernel >= 6.13)."
fi

say "installing into $LIB"
stop_all
rm -rf "$LIB"
mkdir -p "$LIB/voidtray" "$(dirname "$BIN")" "$(dirname "$UNIT")" "$(dirname "$DESKTOP")"
install -m 0644 "$SRC"/voidtray/*.py "$LIB/voidtray/"
install -m 0644 "$SRC/README.md" "$LIB/" 2>/dev/null || true
install -Dm 0644 "$SRC/assets/corsair-void-notifier-256.png" "$LIB/icon.png"

cat > "$BIN" <<EOF
#!/bin/sh
export PYTHONPATH="$LIB\${PYTHONPATH:+:\$PYTHONPATH}"
exec python3 -m voidtray "\$@"
EOF
chmod 0755 "$BIN"

sed -e "s|/usr/bin/$APP|$BIN|" "$SRC/systemd/$APP.service" > "$UNIT"
sed -e "s|/usr/bin/$APP|$BIN|" -e "s|^Icon=.*|Icon=$LIB/icon.png|" \
    "$SRC/systemd/$APP.desktop" > "$DESKTOP"

say "enabling the user service"
systemctl --user daemon-reload
systemctl --user enable --now "$APP.service"

sleep 2
if systemctl --user is-active --quiet "$APP.service"; then
    say "running. The icon should be in your tray now."
else
    warn "service did not start; check:  journalctl --user -u $APP -n 30"
fi

echo
echo "  stop:         systemctl --user stop $APP"
echo "  restart:      systemctl --user restart $APP"
echo "  no autostart: systemctl --user disable $APP"
echo "  settings:     right-click the tray icon > Preferences  (or double-click it)"
