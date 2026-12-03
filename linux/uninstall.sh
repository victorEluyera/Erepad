#!/bin/sh
# Removes Erepad from this Linux computer.
DATA="${XDG_DATA_HOME:-$HOME/.local/share}"
pkill -f "erepad/app/server.py" 2>/dev/null || true
rm -rf "$DATA/erepad" "$DATA/applications/erepad.desktop" "$HOME/.local/bin/erepad"
echo "Erepad removed."
echo "To also remove the controller permission, run:"
echo "  sudo rm /etc/udev/rules.d/60-erepad-uinput.rules /etc/modules-load.d/erepad-uinput.conf"
