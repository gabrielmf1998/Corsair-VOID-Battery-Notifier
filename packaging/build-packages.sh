#!/usr/bin/env bash
# Builds the .rpm (Fedora) and the .pkg.tar.zst (Arch) into dist/.
#
# The Arch package is assembled by hand because makepkg does not exist on
# Fedora. It follows the same package() steps as the PKGBUILD — which stays
# the canonical way to build it on an Arch box.
set -euo pipefail

NAME=corsair-void-battery-notifier
BIN=corsair-void-notifier
RELEASE=1

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# a versão mora num lugar só: voidtray/__init__.py
VERSION=$(sed -n 's/^__version__ = "\(.*\)"$/\1/p' "$ROOT/voidtray/__init__.py")
[ -n "$VERSION" ] || { echo "could not read __version__"; exit 1; }
DIST="$ROOT/dist"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

say() { printf '\033[1m==>\033[0m %s\n' "$*"; }

mkdir -p "$DIST"

# ── source tarball ──────────────────────────────────────────
say "packing the source tarball"
SRCDIR="$WORK/$NAME-$VERSION"
mkdir -p "$SRCDIR"
cp -r "$ROOT"/{voidtray,systemd,assets,packaging,tools,LICENSE,README.md,install.sh} "$SRCDIR/"
rm -rf "$SRCDIR/voidtray/__pycache__" "$SRCDIR/packaging/build-packages.sh"
tar -C "$WORK" -czf "$WORK/$NAME-$VERSION.tar.gz" "$NAME-$VERSION"

# ── RPM ─────────────────────────────────────────────────────
if command -v rpmbuild >/dev/null; then
    say "building the RPM"
    TOP="$WORK/rpm"
    mkdir -p "$TOP"/{BUILD,BUILDROOT,RPMS,SOURCES,SPECS,SRPMS}
    cp "$WORK/$NAME-$VERSION.tar.gz" "$TOP/SOURCES/"
    sed "s/^Version:.*/Version:        $VERSION/" \
        "$ROOT/packaging/fedora/$NAME.spec" > "$TOP/SPECS/$NAME.spec"
    rpmbuild --define "_topdir $TOP" -bb "$TOP/SPECS/$NAME.spec" >"$WORK/rpm.log" 2>&1 || {
        tail -25 "$WORK/rpm.log"; exit 1; }
    find "$TOP/RPMS" -name '*.rpm' -exec cp {} "$DIST/" \;
    say "RPM: $(find "$DIST" -name "$NAME-$VERSION*.rpm" -printf '%f\n' | head -1)"
else
    say "rpmbuild missing, skipping the RPM"
fi

# ── Arch package ────────────────────────────────────────────
say "building the Arch package"
PKGDIR="$WORK/pkg"
mkdir -p "$PKGDIR"

install -d "$PKGDIR/usr/share/$NAME/voidtray"
install -m 0644 "$ROOT"/voidtray/*.py "$PKGDIR/usr/share/$NAME/voidtray/"
install -Dm 0755 "$ROOT/packaging/$BIN"            "$PKGDIR/usr/bin/$BIN"
install -Dm 0644 "$ROOT/systemd/$BIN.service"      "$PKGDIR/usr/lib/systemd/user/$BIN.service"
install -Dm 0644 "$ROOT/systemd/$BIN.desktop"      "$PKGDIR/usr/share/applications/$BIN.desktop"
for size in 48 64 128 256; do
    install -Dm 0644 "$ROOT/assets/$BIN-${size}.png" \
        "$PKGDIR/usr/share/icons/hicolor/${size}x${size}/apps/$BIN.png"
done
install -Dm 0644 "$ROOT/LICENSE"   "$PKGDIR/usr/share/licenses/$NAME/LICENSE"
install -Dm 0644 "$ROOT/README.md" "$PKGDIR/usr/share/doc/$NAME/README.md"

SIZE=$(du -sb "$PKGDIR" | cut -f1)
cat > "$PKGDIR/.PKGINFO" <<EOF
pkgname = $NAME
pkgbase = $NAME
pkgver = $VERSION-$RELEASE
pkgdesc = Corsair VOID headset battery notifier for the system tray
url = https://github.com/gabrielmf1998/Corsair-VOID-Battery-Notifier
builddate = $(date +%s)
packager = Gabriel Marques Ferrarezi <110578985+gabrielmf1998@users.noreply.github.com>
size = $SIZE
arch = any
license = MIT
depend = python
depend = pyside6
optdepend = sound-theme-freedesktop: extra alert sounds
optdepend = plasma-workspace: KDE battery sounds (battery-caution, battery-full)
EOF

cd "$PKGDIR"
# Os arquivos têm que ir como root:root — sem isso o pacman instala tudo com o
# uid de quem empacotou. O makepkg resolve com fakeroot; aqui é mais direto
# forçar no bsdtar. --no-xattrs tira os rótulos de SELinux do Fedora, que não
# têm o que fazer num pacote de Arch.
TAROPTS=(--no-xattrs --no-fflags --uid 0 --gid 0 --uname root --gname root)

# .MTREE: mesmo formato que o makepkg gera, para o pacman verificar os arquivos
LANG=C bsdtar "${TAROPTS[@]}" -czf .MTREE --format=mtree \
    --options='!all,use-set,type,uid,gid,mode,time,size,md5,sha256,link' \
    .PKGINFO usr
# .PKGINFO tem que ser a primeira entrada do tar
LANG=C bsdtar "${TAROPTS[@]}" -cf - .PKGINFO .MTREE usr |
    zstd -q -c -T0 -18 > "$DIST/$NAME-$VERSION-$RELEASE-any.pkg.tar.zst"
say "Arch: $NAME-$VERSION-$RELEASE-any.pkg.tar.zst"

cd "$DIST"
sha256sum ./*.rpm ./*.pkg.tar.zst > SHA256SUMS 2>/dev/null || true
say "done. Artifacts in dist/:"
ls -1sh "$DIST"
