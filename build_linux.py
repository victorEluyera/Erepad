"""Packs the Linux version: dist/Erepad-linux.tar.gz (runs from source with Python 3).
Usage:  python build_linux.py"""
import io
import tarfile
import time
from pathlib import Path

ROOT = Path(__file__).parent
OUT = ROOT / "dist" / "Erepad-linux.tar.gz"
TOP = "erepad"

README = """Erepad for Linux
================
Use your phone as an Xbox controller, mouse and keyboard on this computer.

Install (one time):
  1. Open a terminal in this folder.
  2. Run:  ./install.sh
     (it asks for your password once, so Erepad can make virtual controllers)
  3. Log out and back in if it tells you to.

Play:
  Start "Erepad" from your apps menu, or type  erepad  in a terminal.
  Scan the QR code with your phone (same Wi-Fi) and play.

Remove:  ~/.local/share/erepad/uninstall.sh

Developed by Victor Eluyera.
"""


def add(tar, name, data, mode=0o644):
    info = tarfile.TarInfo(f"{TOP}/{name}")
    info.size, info.mode, info.mtime = len(data), mode, int(time.time())
    tar.addfile(info, io.BytesIO(data))


def lf(path):
    return path.read_bytes().replace(b"\r\n", b"\n")


def main():
    OUT.parent.mkdir(exist_ok=True)
    with tarfile.open(OUT, "w:gz") as tar:
        for name in ("server.py", "linux_input.py", "tlscert.py"):
            add(tar, name, lf(ROOT / name))
        for name in ("install.sh", "uninstall.sh"):
            add(tar, name, lf(ROOT / "linux" / name), 0o755)
        add(tar, "icon.png", (ROOT / "assets" / "icon.png").read_bytes())
        add(tar, "README.txt", README.encode())
        for f in sorted((ROOT / "static").rglob("*")):
            if f.is_file() and not f.name.startswith("zz_"):
                data = f.read_bytes()
                if f.suffix in (".html", ".js", ".css", ".svg", ".json", ".txt"):
                    data = data.replace(b"\r\n", b"\n")
                add(tar, "static/" + f.relative_to(ROOT / "static").as_posix(), data)
    print(f"{OUT}  ({OUT.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
