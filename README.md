# Corsair VOID Battery Notifier

Tray icon that monitors the battery of **Corsair VOID wireless headsets** on Linux.
No window in your way, no daemon of its own, no telemetry — it reads sysfs and draws.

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

The `~` means *held value, not a live reading*. A menu entry explains it in place, and a
held value never raises a warning — an alarm about a number the app knows is wrong would
be worse than staying quiet.

State lives in `~/.local/state/void-tray/state.json`, outside `/tmp`, so it survives a
reboot; the measurements behind the time estimate sit next to it in `eta.json`.

---

## What you get

![preferences](assets/preferences.png)

### 23 icon styles

All drawn as vectors at runtime — no image files, crisp at 22px in the tray and at 128px
in a notification. Five are Corsair themed: the sails mark, the sails on a badge, in a
ring gauge, on a shield, and the headset with the sails stamped on the cup.

`Headset` · `Headset (solid)` · `VOID — sails on cup` · `Headset with boom mic` ·
`Corsair sails` · `Corsair badge` · `Corsair ring` · `Corsair shield` · `Battery` ·
`Battery (upright)` · `Battery with bolt` · `Ring gauge` · `Double ring` · `Arc gauge` ·
`Bars` · `Dots` · `Segmented ring` · `Capsule` · `Hexagon` · `Shield` · `Tank` ·
`Number badge` · `Cell`

### 36 animation effects, assigned per event

The v1 animation was one hardcoded motion per style. Now the shape and the motion are
separate things, so **every effect works with every style** — and you pick a different one
for each event:

| Event | Effects offered |
|---|---|
| **Charging** | Liquid rise · Liquid wave · Fill rise · Comet · Shine sweep · Scan line · Rising sparks · Lightning bolt · Electric arcs · Ripple · Orbiting dot · Pulse · Breathe · Throb · Steady glow |
| **Fully charged** | Halo rings · Sparkle · Shine sweep · Pop · Checkmark · Breathe · Steady glow · Pulse · Comet · Ripple |
| **Low battery** | Breathe · Pulse · Blink · Heartbeat flash · Throb · Shake · Halo rings · Alert badge · Draining · Steady glow |
| **Critical battery** | Heartbeat flash · Blink · Strobe · Shake · Alert badge · Pulse · Breathe · Halo rings · Draining · Throb |
| **Normal (idle)** | Breathe · Steady glow · Pulse · Shine sweep · Comet · Orbiting dot |
| **Any of them** | Rainbow · More rainbow · Crazy rainbow · Rainbow glitch · Crazy rainbow glitch · Glitch · Crazy glitch · VHS · Party lights · Neon flicker · None |

![rainbow and glitch effects](assets/effects.png)

The glitch family is not a decoration painted on top — it post-processes the
finished frame, so the tear takes the number, the sails and everything else with
it. Channel splitting, band displacement and noise are all done with Qt
composition modes rather than per-pixel Python, which is why the heaviest one
still costs under a millisecond a frame before the cache even gets involved.

The rainbow family recolours through `SourceAtop`, so the colour follows
whatever silhouette the chosen style has, exactly.

Charging fills the icon the honest way: the **real level stays solid** underneath and the
rising wave on top is drawn translucent, so the animation never pretends the battery is
fuller than it is. Ring-shaped styles fill by angle, filled shapes fill like liquid, with
a wave surface you can see.

The animation timer **only runs when there is something to animate**, and the rendered
frames are cached: after one loop the animation costs about **0.5% of one core** at 30 fps.

### 37 colour schemes

Level based (green / amber / red, following *your* thresholds), a smooth spectrum,
a full rainbow mapped to the level, monochrome, seven gradients (`Fire` · `Ice` ·
`Toxic` · `Sunset` · `Ocean` · `Candy` · `Cyberpunk`), twenty-five fixed accents,
and **any colour you pick** from a colour dialog.

### Everything else you can set

| | |
|---|---|
| Thresholds | low %, critical %, what counts as "fully charged", repeat interval |
| Notifications | per event, plus how long they stay on screen, plus a test button |
| Sounds | per event — critical, low, full, charger plugged in, headset connected, headset disconnected |
| Sound source | anything in the sound themes installed on the machine, **or any audio file you point at**, with a volume slider and a play button per row |
| Animation | effect per event, speed, frame rate (12–60), how long the full-charge animation lasts |
| Time left | shown or hidden, with the measurements it rests on and a reset button |
| Icon | style, colour, glow strength, line weight, percentage shown inside the icon |
| General | polling interval, start at login, update checking |

Every control applies **immediately**, with a live preview of the icon at the three sizes
a tray actually asks for. There is no OK button to forget to press.

### Time remaining, measured rather than guessed

The headset reports one number — a percentage — and nothing else. No current, no
voltage, no time. So there is no ETA to read anywhere, and inventing one from a
datasheet figure would be a decoration, not information. This app measures it on
your machine instead:

| | How the number is obtained |
|---|---|
| **On battery** | Every reading adds the time since the previous one and the level difference to an hourly tally. The drain is the total drop over the total time *actually watched*, so evidence accumulates across sessions and across days — turning the headset off cuts the pair, it does not throw the measurement away. |
| **Charging** | Cannot be watched live: the reading is voltage based and jumps to ~100% the moment the cable goes in, so the displayed level is frozen. What can be measured is a charge that *finished*: plugged in at X%, driver said `Full` after T → `(100-X)/T`. Or plugged in at X%, unplugged, reading settled at Y → `(Y-X)/T`. Both are real percentage gains over a stopwatch. A charge timed end to end outranks a fragment, and anything under 5 %/h is thrown out — that is a cable that was not charging. |

**The first minutes after the headset powers on are discarded.** Measured on the
author's machine: the reading fell 72% → 65% in four minutes, which is 105 %/h.
No battery drains like that — it is the voltage sagging under load, the same
effect that makes the reading jump when the cable goes in. Counting it would
turn "no number" into "wrong number".

Until there is enough evidence — 15 minutes watched and a 2% drop for the drain,
one timed charge for the charge rate — the app says *what it is still waiting
for, with the progress so far*, instead of printing a number. **Preferences →
General → Time remaining** shows the measured rates, what they rest on, and a
button to throw them away and start over. The same lines go into **Copy
diagnostics**.

### Update check

**Preferences → General → Check for updates now**, or the same entry in the tray menu. It
asks the GitHub releases API what the latest tag is, compares it with the running version
and, if there is a newer one, shows the release notes with a button to open the download
page. There is an optional once-a-day check, **shipped turned off**.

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
read — the problem is the driver or the headset, not the app. **Copy diagnostics** in the
menu puts exactly that, plus what the app is showing and why, on your clipboard.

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
sudo dnf install ./corsair-void-battery-notifier-2.1.1-1.fc46.noarch.rpm
systemctl --user enable --now corsair-void-notifier
```

### Arch, CachyOS, EndeavourOS, Manjaro

```bash
sudo pacman -U ./corsair-void-battery-notifier-2.1.1-1-any.pkg.tar.zst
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
**Start at login** toggle in the menu and in Preferences.

Upgrading from 1.0 keeps your settings — the renamed keys are migrated on first start.

### Building the packages

```bash
./packaging/build-packages.sh     # writes dist/*.rpm and dist/*.pkg.tar.zst
```

The version comes from `voidtray/__init__.py`, so it is never out of sync. Needs
`rpmbuild` for the RPM; the Arch package is assembled with `bsdtar` + `zstd` so it can be
produced on a non-Arch machine, and the `PKGBUILD` stays the canonical recipe.

---

## Privacy and footprint

The app reads `/sys/class/power_supply/corsair-void-*-battery` every 8 seconds by default
and draws. It has no config server, no analytics, and no background helper.

**One thing talks to the network**: the update check, against `api.github.com`, and only
when you press the button or turn on the once-a-day check — which ships **off**. Nothing
else in the app opens a socket. Until 1.0 the bundled systemd unit enforced that with
`PrivateNetwork=yes`; the line is still in the unit file, commented, with a note — put it
back and the rest of the app carries on working, the update button just reports that it
could not reach GitHub.

Sounds go out through PipeWire over a unix socket, which network isolation does not touch.

---

## Layout

```
voidtray/
├── battery.py   sysfs reading + the held-value policy
├── shapes.py    the 23 icon geometries (cached, colour-free)
├── effects.py   the 36 animation effects, shape agnostic
├── eta.py       measures the drain and learns the charge rate
├── icons.py     renderer: shape + effect + colour -> QIcon
├── sounds.py    catalogue of system sounds + playback
├── config.py    every setting, its default and its range
├── prefs.py     the preferences window, with live previews
├── updates.py   the GitHub release check (the only network code)
└── app.py       the tray, the menu, the alerts
tools/           contact sheets and screenshots, all rendered offscreen
packaging/
├── fedora/      RPM spec
├── arch/        PKGBUILD
└── build-packages.sh
```

A shape only describes geometry — a fillable silhouette, an optional centreline and which
way it fills. An effect only manipulates the drawing context, in three moments: `pre`
before the shape is drawn, `post` over it, and `pixel` on the finished image. That is the
whole reason 23 × 36 combinations exist without 828 special cases.

Regenerating the images in this README:

```bash
python3 tools/make_assets.py            # app icons + assets/styles.png
python3 tools/make_screenshot.py icon   # assets/preferences.png
python3 tools/fx_strip.py /tmp/fx.png charging ring 62   # one effect per row
python3 tools/showcase.py void          # assets/effects.png
```

---

## Credits

The hard part — talking to the headset — is the **`hid-corsair-void`** kernel driver by
[Stuart Hayhurst](https://github.com/stuarthayhurst/corsair-void-driver). This project is
just a tray icon on top of the `power_supply` interface it exposes.

MIT licensed.
