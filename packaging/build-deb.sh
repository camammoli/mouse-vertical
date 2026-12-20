#!/bin/sh
# Arma mouse-vertical_<versión>_all.deb en ./dist (usa fakeroot si está). Uso: packaging/build-deb.sh
set -e
AQUI="$(cd "$(dirname "$0")/.." && pwd)"
VER=$(sed -n "s/^VERSION = '\(.*\)'/\1/p" "$AQUI/mouse_vertical.py")
TMP=$(mktemp -d); P="$TMP/mouse-vertical_${VER}_all"
install -d "$P/DEBIAN" "$P/usr/lib/mouse-vertical" "$P/usr/bin" "$P/usr/share/applications" "$P/usr/share/doc/mouse-vertical"
install -m 755 "$AQUI/mouse_vertical.py" "$P/usr/lib/mouse-vertical/"
printf '#!/bin/sh\nexec python3 /usr/lib/mouse-vertical/mouse_vertical.py "$@"\n' > "$P/usr/bin/mouse-vertical"; chmod 755 "$P/usr/bin/mouse-vertical"
sed "s#@BIN@#mouse-vertical#g" "$AQUI/mouse-vertical.desktop" | grep -v '^TryExec' > "$P/usr/share/applications/mouse-vertical.desktop"
install -m 644 "$AQUI/README.md" "$AQUI/FAQ.md" "$P/usr/share/doc/mouse-vertical/"
gzip -9n -c "$AQUI/CHANGELOG.md" > "$P/usr/share/doc/mouse-vertical/CHANGELOG.md.gz"
printf 'mouse-vertical (%s) unstable; urgency=low\n\n  * Versión %s. Historial completo en CHANGELOG.md.gz.\n\n -- Carlos Mammoli <camammoli@users.noreply.github.com>  %s\n' "$VER" "$VER" "$(date -R)" | gzip -9n > "$P/usr/share/doc/mouse-vertical/changelog.gz"
cat > "$P/usr/share/doc/mouse-vertical/copyright" <<C
Mouse vertical - (c) 2026 Carlos Mammoli - MG Digital
Licencia MIT. Texto completo: https://opensource.org/license/mit
Código: https://github.com/camammoli/mouse-vertical
C
SIZE=$(du -sk "$P/usr" | cut -f1)
cat > "$P/DEBIAN/control" <<C
Package: mouse-vertical
Version: $VER
Section: utils
Priority: optional
Architecture: all
Depends: python3, python3-gi, gir1.2-gtk-3.0, xinput, libx11-6, libxtst6
Installed-Size: $SIZE
Maintainer: Carlos Mammoli <camammoli@users.noreply.github.com>
Homepage: https://github.com/camammoli/mouse-vertical
Description: configurador de botones, velocidad y scroll para mouse (X11)
 Asigna acciones a cada botón (teclas, atajos, programas, secuencias de texto),
 ajusta velocidad, aceleración y scroll, y permite perfiles por aplicación.
 Pensado para mouses verticales con botones extra. Solo X11; usa xinput y XTest.
C
mkdir -p "$AQUI/dist"
if command -v fakeroot >/dev/null; then fakeroot dpkg-deb --build "$P" "$AQUI/dist/" >/dev/null; else dpkg-deb --root-owner-group --build "$P" "$AQUI/dist/" >/dev/null; fi
rm -rf "$TMP"; echo "Listo: dist/mouse-vertical_${VER}_all.deb"
