%global appname corsair-void-battery-notifier
%global bindir  corsair-void-notifier

Name:           %{appname}
Version:        2.1.1
Release:        1%{?dist}
Summary:        Corsair VOID headset battery notifier for the system tray

License:        MIT
URL:            https://github.com/gabrielmf1998/Corsair-VOID-Battery-Notifier
Source0:        %{name}-%{version}.tar.gz

BuildArch:      noarch
BuildRequires:  systemd-rpm-macros

Requires:       python3
Requires:       python3-pyside6
Recommends:     sound-theme-freedesktop
# battery reporting needs the in-kernel hid-corsair-void driver (Linux >= 6.13)
Recommends:     kernel >= 6.13

%description
Tray icon that monitors the battery of Corsair VOID wireless headsets.

The VOID gauge is voltage based, so the reading jumps to around 90% the moment
you plug the cable in, even on a dead battery. This app discards the reading
while charging and holds the last trustworthy value instead of showing a
number it knows is wrong.

Twenty-three vector icon styles (five Corsair themed), thirty-seven colour
schemes including gradients and a custom colour, and thirty-six animation
effects you can assign per event: charging, fully charged, low battery,
critical battery and idle. Every effect works with every style, rainbow and
glitch families included, and there is a preferences window with a live preview
so you can see what you are choosing.

It also tells you how much time is left, measured rather than guessed: the
drain is fitted from how fast the percentage really falls, and the charge rate
is learned from charges timed on the machine. With too little measured it says
so instead of printing a number.

Thresholds, repeat interval, desktop notifications, per-event sounds picked
from the sound themes already installed (or any file you point at), volume,
frame rate and animation speed are all configurable.

It reads sysfs and draws. The only thing that touches the network is the
"Check for updates" button, and the once-a-day check it can do instead, which
ships turned off.

%prep
%autosetup -n %{name}-%{version}

%build
# pure python, nothing to build

%install
install -d %{buildroot}%{_datadir}/%{appname}/voidtray
install -m 0644 voidtray/*.py %{buildroot}%{_datadir}/%{appname}/voidtray/

install -Dm 0755 packaging/%{bindir} %{buildroot}%{_bindir}/%{bindir}
install -Dm 0644 systemd/%{bindir}.service \
    %{buildroot}%{_userunitdir}/%{bindir}.service
install -Dm 0644 systemd/%{bindir}.desktop \
    %{buildroot}%{_datadir}/applications/%{bindir}.desktop

for size in 48 64 128 256; do
    install -Dm 0644 assets/%{bindir}-${size}.png \
        %{buildroot}%{_datadir}/icons/hicolor/${size}x${size}/apps/%{bindir}.png
done

%files
%license LICENSE
%doc README.md
%{_datadir}/%{appname}/
%{_bindir}/%{bindir}
%{_userunitdir}/%{bindir}.service
%{_datadir}/applications/%{bindir}.desktop
%{_datadir}/icons/hicolor/*/apps/%{bindir}.png

%post
# deliberately not auto-enabled: it is a per-user tray app.
# the user runs:  systemctl --user enable --now corsair-void-notifier

%changelog
* Sat Aug 29 2026 Gabriel Marques Ferrarezi <110578985+gabrielmf1998@users.noreply.github.com> - 1.0.0-1
- First release.
