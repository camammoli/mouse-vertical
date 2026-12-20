#!/bin/sh
# Instala el lanzador para el usuario actual (sin sudo): comando "mouse-vertical" y entrada de menú.
set -e
aqui=$(cd "$(dirname "$0")" && pwd)
mkdir -p "$HOME/.local/bin" "$HOME/.local/share/applications"
ln -sf "$aqui/mouse_vertical.py" "$HOME/.local/bin/mouse-vertical"
sed "s#@BIN@#$HOME/.local/bin/mouse-vertical#g" "$aqui/mouse-vertical.desktop" > "$HOME/.local/share/applications/mouse-vertical.desktop"
echo "Listo. Buscá «Mouse vertical» en el menú o corré: mouse-vertical"
