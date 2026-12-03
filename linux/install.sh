#!/bin/sh
# Erepad for Linux: installs for your user, adds "Erepad" to your apps menu and an
# `erepad` command. Run it as yourself (not with sudo): it asks for your password
# once, only to let Erepad create virtual controllers (/dev/uinput).
set -e

if [ "$(id -u)" = "0" ]; then
  echo "Please run ./install.sh without sudo. It will ask for your password when needed."
  exit 1
fi

HERE=$(cd "$(dirname "$0")" && pwd)
DATA="${XDG_DATA_HOME:-$HOME/.local/share}"
APP="$DATA/erepad"
BIN="$HOME/.local/bin"

say() { printf '\n\033[1;32m==> %s\033[0m\n' "$1"; }

say "Checking Python"
if ! command -v python3 >/dev/null 2>&1; then
  echo "Python 3 is needed. Install it first, for example:"
  echo "  Ubuntu/Debian/Mint:  sudo apt install python3 python3-venv"
  echo "  Fedora:              sudo dnf install python3"
  echo "  Arch:                sudo pacman -S python"
  exit 1
fi
python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' || {
  echo "Erepad needs Python 3.10 or newer."; exit 1; }

say "Copying Erepad to $APP"
mkdir -p "$APP"
rm -rf "$APP/app"
mkdir -p "$APP/app"
cp -r "$HERE/server.py" "$HERE/linux_input.py" "$HERE/tlscert.py" "$HERE/static" "$APP/app/"
cp "$HERE/icon.png" "$APP/icon.png"
cp "$HERE/uninstall.sh" "$APP/uninstall.sh"
chmod +x "$APP/uninstall.sh"

say "Installing Python parts (websockets, segno, evdev)"
if [ ! -x "$APP/venv/bin/python" ]; then
  python3 -m venv --system-site-packages "$APP/venv" || {
    echo "Could not make a Python environment. On Ubuntu/Debian/Mint run:"
    echo "  sudo apt install python3-venv"
    echo "then run ./install.sh again."
    exit 1; }
fi
"$APP/venv/bin/python" -m pip install -q --upgrade pip >/dev/null 2>&1 || true
"$APP/venv/bin/python" -m pip install -q "websockets>=12" "segno>=1.6"
if ! "$APP/venv/bin/python" -c 'import evdev' 2>/dev/null; then
  "$APP/venv/bin/python" -m pip install -q evdev || {
    echo "Could not install evdev with pip. Install your system's package, then run ./install.sh again:"
    echo "  Ubuntu/Debian/Mint:  sudo apt install python3-evdev"
    echo "  Fedora:              sudo dnf install python3-evdev"
    echo "  Arch:                sudo pacman -S python-evdev"
    exit 1; }
fi

say "Letting Erepad create virtual controllers (needs your password once)"
RULE='KERNEL=="uinput", SUBSYSTEM=="misc", MODE="0660", GROUP="input", OPTIONS+="static_node=uinput", TAG+="uaccess"'
echo "$RULE" | sudo tee /etc/udev/rules.d/60-erepad-uinput.rules >/dev/null
echo uinput | sudo tee /etc/modules-load.d/erepad-uinput.conf >/dev/null
sudo modprobe uinput || true
sudo udevadm control --reload-rules || true
sudo udevadm trigger --name-match=uinput || sudo udevadm trigger || true
NEED_RELOGIN=0
if getent group input >/dev/null 2>&1 && ! id -nG "$USER" | tr ' ' '\n' | grep -qx input; then
  sudo usermod -aG input "$USER" && NEED_RELOGIN=1
fi

if command -v ufw >/dev/null 2>&1 && sudo ufw status 2>/dev/null | grep -q "Status: active"; then
  say "Opening Erepad's ports in the firewall (ufw)"
  sudo ufw allow 8000,8765,8443/tcp comment "Erepad" >/dev/null
elif command -v firewall-cmd >/dev/null 2>&1 && sudo firewall-cmd --state >/dev/null 2>&1; then
  say "Opening Erepad's ports in the firewall (firewalld)"
  for p in 8000 8765 8443; do sudo firewall-cmd -q --permanent --add-port=$p/tcp; done
  sudo firewall-cmd -q --reload
fi

say "Adding the erepad command and the apps-menu entry"
mkdir -p "$BIN" "$DATA/applications"
cat > "$BIN/erepad" <<EOF
#!/bin/sh
# Starts Erepad. If it stops, it starts again (close the window to quit).
cd "$APP/app"
first=1
while true; do
  if [ \$first = 1 ]; then "$APP/venv/bin/python" -u server.py "\$@"; else "$APP/venv/bin/python" -u server.py --no-browser "\$@"; fi
  code=\$?
  first=0
  [ \$code = 0 ] && exit 0
  echo "Erepad stopped. Restarting in 2 seconds (close this window to quit)..."
  sleep 2
done
EOF
chmod +x "$BIN/erepad"
cat > "$DATA/applications/erepad.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Erepad
Comment=Use your phone as a game controller, mouse and keyboard
Exec=$BIN/erepad
Icon=$APP/icon.png
Terminal=true
Categories=Game;Utility;
EOF
command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database "$DATA/applications" >/dev/null 2>&1 || true

say "Done!"
echo "Start Erepad from your apps menu, or type:  erepad"
if [ "$NEED_RELOGIN" = 1 ]; then
  echo
  echo "One more step: log out and back in (or restart) once, so the controller"
  echo "permission applies. Until then Erepad works as keyboard + mouse."
fi
case ":$PATH:" in *":$BIN:"*) ;; *) echo "(If the erepad command isn't found, log out and back in.)";; esac
