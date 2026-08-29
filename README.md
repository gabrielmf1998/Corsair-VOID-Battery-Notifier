# Corsair VOID Battery Notifier

Tray icon that monitors the battery of **Corsair VOID wireless headsets** on Linux.
That is all it does: no window, no internet, nothing else running in the background.

![icon styles](assets/styles.png)

Written in PySide6 (Qt 6), so it registers as a native **StatusNotifierItem** — it works
on Wayland without XWayland and without a legacy tray.

---

## Why this exists

The VOID battery gauge is **voltage based — it does not count charge**. Plugging in the
cable raises the terminal voltage immediately and the reading jumps: with a **dead**
battery the driver reports around **90%**.

No constant offset fixes it. The kernel driver itself notes *"Seems to report ~54 higher
than reality when charging. Capped at 100"* — but that is an average, badly wrong at the
extremes, and the driver applies no correction. Subtracting 54 from 88 would claim 34% on
an empty battery.

So this app **discards the reading while charging** and holds the last trustworthy value:

| State | What you see |
|---|---|
| charging | last good value, marked with `~` |
| on battery, first 150s after unplugging | still held — voltage takes ~2 min to settle |
| on battery, settled | the real reading, which becomes the new "last good" |
| fully charged | 100% |

The `~` means *held value, not a live reading*. A menu entry explains it in place.

State lives in `~/.local/state/void-tray/state.json`, outside `/tmp`, so it survives a
reboot.

---

## Supported headsets

Support comes from the in-kernel **`hid-corsair-void`** driver by Stuart Hayhurst, merged
in **Linux 6.13**. The list below is the driver's own device table.

### Wireless — these have a battery, this app is for them

| Model | USB IDs (vendor `1b1c`) |
|---|---|
| VOID Wireless | `0a0c` `0a2b` `1b23` `1b25` `1b27` |
| VOID Pro Wireless | `0a14` `0a16` `0a1a` |
| VOID Elite Wireless | `0a51` `0a55` `0a75` |

### Wired — recognised by the driver, but **no battery to report**

| Model | USB IDs |
|---|---|
| VOID USB | `0a0f` `1b1c` `1b29` `1b2a` |
| VOID Surround | `0a30` `0a31` |
| VOID Pro USB | `0a17` `0a1d` |
| VOID Pro Surround | `0a18` `0a1e` `0a1f` |
| VOID Elite USB | `0a52` `0a56` |
| VOID Elite Surround | `0a53` `0a57` |

On a wired model the app simply shows *disconnected* — there is no battery in the device,
so there is nothing to monitor. That is expected, not a bug.

> The newer **VOID Wireless v2** is **not** in this table. If your headset is not listed,
> check `lsusb | grep 1b1c` and compare against the driver's current device table.

### Checking your own machine

```bash
lsusb | grep -i 1b1c                       # is the dongle there?
lsmod | grep hid_corsair_void              # is the driver loaded?
ls /sys/class/power_supply/                # you want corsair-void-N-battery
cat /sys/class/power_supply/corsair-void-*-battery/{capacity,status}
```

If `/sys/class/power_supply/corsair-void-*-battery` does not exist, this app has nothing to
read — the problem is the driver or the headset, not the app.

---

## Requirements

| | |
|---|---|
| Kernel | **≥ 6.13** for `hid-corsair-void` |
| Python | 3.9+ |
| Qt bindings | **PySide6** (`python3-pyside6` on Fedora, `pyside6` on Arch) |
| Tray | anything speaking StatusNotifierItem — KDE Plasma, and most Wayland bars |
| Sounds *(optional)* | the KDE and freedesktop sound themes already on most desktops |

No compiler, no build step, no daemon of its own.

---

## Install

### Fedora / Fedora KDE, Nobara, and other RPM distros

```bash
sudo dnf install ./corsair-void-battery-notifier-1.0.0-1.fc46.noarch.rpm
systemctl --user enable --now corsair-void-notifier
```

### Arch, CachyOS, EndeavourOS, Manjaro

```bash
sudo pacman -U ./corsair-void-battery-notifier-1.0.0-1-any.pkg.tar.zst
systemctl --user enable --now corsair-void-notifier
```

Or build it yourself from the recipe, which is the canonical route on Arch:

```bash
cd packaging/arch && makepkg -si
```

### Anything else — install from source, no root

```bash
./install.sh          # installs under ~/.local, enables the user service
./install.sh --remove
```

Packages are **not** auto-enabled on install: this is a per-user tray app, so you decide
which user runs it. That is the `systemctl --user enable --now` line above, or the
**Start at login** toggle in the menu.

### Building the packages

```bash
./packaging/build-packages.sh     # writes dist/*.rpm and dist/*.pkg.tar.zst
```

Needs `rpmbuild` for the RPM. The Arch package is assembled with `bsdtar` + `zstd` so it
can be produced on a non-Arch machine; the `PKGBUILD` stays the canonical recipe.

---

## What you get

**Nine icon styles**, all drawn as vectors at runtime — no image files, crisp at 22px in
the tray and at 128px in a notification. Four are Corsair themed: the sails mark, the sails
on a badge, the sails in a ring gauge, and the headset with the sails stamped on the cup.

**Nine colour schemes**: level based (green above 50%, amber 20–50, red below 20),
monochrome, and seven fixed accents. Below 20% the icon pulses in any scheme, so urgency
survives your colour choice.

**A charging animation per style**, not one generic bolt over everything:

| Style | While charging |
|---|---|
| Headset, VOID | an energy pulse runs along the headband |
| Corsair sails | a band of light sweeps up through the sails |
| Badges | the badge fills in a loop behind the mark |
| Rings | a bright segment orbits the arc |
| Battery | fill sweep with a pulsing bolt |
| Bars | segments above the level light in sequence |

The animation timer only runs while charging or below 20% on battery. Otherwise it is
stopped — no CPU spent redrawing an unchanged frame.

**Warnings** at 20%, 10% and 5%, once per threshold, plus connect and disconnect.
**Sounds** on critical battery and on full charge, picked from the sound themes already
installed. Nothing fires over a held value — that would be an alarm about a number the app
knows is fake.

---

## Privacy and footprint

The bundled systemd user unit runs the app with **`PrivateNetwork=yes`**: the process has
no network stack at all. Not a promise in a README — the kernel enforces it. Audio still
works, because PipeWire is reached over a unix socket, which network isolation does not
touch.

Polling is every 8 seconds, since the driver updates slowly. Idle cost is one `read()` of a
sysfs file per tick.

---

## Layout

```
voidtray/
├── battery.py   sysfs reading + the held-value policy
├── icons.py     the nine drawings and their charging animations
├── sounds.py    catalogue of system sounds + playback
└── app.py       the tray, the menu, the alerts
packaging/
├── fedora/      RPM spec
├── arch/        PKGBUILD
└── build-packages.sh
```

---

## Credits

The hard part — talking to the headset — is the **`hid-corsair-void`** kernel driver by
[Stuart Hayhurst](https://github.com/stuarthayhurst/corsair-void-driver). This project is
just a tray icon on top of the `power_supply` interface it exposes.

MIT licensed.
