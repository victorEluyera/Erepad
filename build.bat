@echo off
rem Builds dist\Erepad.exe (about 13 MB). Needs: pip install pyinstaller -r requirements.txt
python -m PyInstaller --noconfirm --onefile --name Erepad --icon assets/icon.ico --add-data "static;static" --hidden-import installer --hidden-import tlscert --hidden-import win_input --exclude-module linux_input --exclude-module evdev --collect-all vgamepad --collect-all segno --collect-submodules websockets.asyncio ^
  --exclude-module _hashlib --exclude-module bz2 --exclude-module _bz2 --exclude-module lzma --exclude-module _lzma ^
  --exclude-module _zstd --exclude-module compression.zstd --exclude-module decimal --exclude-module _decimal --exclude-module tkinter --exclude-module unittest ^
  --exclude-module pydoc --exclude-module pyexpat --exclude-module xml.parsers --exclude-module xml.dom --exclude-module xml.etree ^
  --exclude-module websockets.trio --exclude-module websockets.sync --exclude-module websockets.legacy --exclude-module websockets.cli server.py
