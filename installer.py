"""Self-install for Erepad.exe.

The file people download from the landing page is both the installer and the app:
- Run from anywhere (e.g. Downloads): it copies itself to
  %LOCALAPPDATA%\\Programs\\Erepad, adds Start menu + desktop shortcuts, an entry in
  Settings > Apps (for uninstalling), and the erepad:// link so the landing page's
  "Launch Erepad" button can open it. Then it starts the installed copy.
- Run from the install folder: it is just the app.
No admin rights are needed; everything is per-user.

Test overrides (so tests don't touch the real Desktop or registry):
  EREPAD_INSTALL_DIR, EREPAD_SHORTCUT_DIR, EREPAD_REG_PREFIX
"""
import ctypes
import os
import shutil
import subprocess
import sys
import winreg
from pathlib import Path

APP = "Erepad"
CREATE_NEW_CONSOLE, CREATE_NO_WINDOW, DETACHED = 0x10, 0x08000000, 0x08
REG_PREFIX = os.environ.get("EREPAD_REG_PREFIX", "")
UNINSTALL_KEY = REG_PREFIX + r"Software\Microsoft\Windows\CurrentVersion\Uninstall\Erepad"
PROTOCOL_KEY = REG_PREFIX + r"Software\Classes\erepad"


def install_dir():
    return Path(os.environ.get("EREPAD_INSTALL_DIR") or Path(os.environ["LOCALAPPDATA"]) / "Programs" / APP)


def installed_exe():
    return install_dir() / f"{APP}.exe"


def frozen():
    return getattr(sys, "frozen", False)


def running_from_install():
    try:
        return Path(sys.executable).resolve().parent == install_dir().resolve()
    except OSError:
        return False


def _ps(script):
    subprocess.run(["powershell", "-NoProfile", "-Command", script], creationflags=CREATE_NO_WINDOW,
                   capture_output=True, timeout=30)


def _shortcut_dirs():
    test = os.environ.get("EREPAD_SHORTCUT_DIR")
    if test:
        return [Path(test) / "Desktop", Path(test) / "Programs"]
    out = subprocess.run(["powershell", "-NoProfile", "-Command",
                          "[Environment]::GetFolderPath('Desktop'); [Environment]::GetFolderPath('Programs')"],
                         capture_output=True, text=True, creationflags=CREATE_NO_WINDOW, timeout=30).stdout
    return [Path(p) for p in out.split() if p.strip()][:2] if out else []


def _make_shortcuts(exe):
    for d in _shortcut_dirs():
        d.mkdir(parents=True, exist_ok=True)
        lnk = str(d / f"{APP}.lnk").replace("'", "''")
        target = str(exe).replace("'", "''")
        _ps(f"$s=(New-Object -ComObject WScript.Shell).CreateShortcut('{lnk}');"
            f"$s.TargetPath='{target}';$s.WorkingDirectory='{str(exe.parent)}';"
            f"$s.IconLocation='{target},0';$s.Description='Use your phone as a game pad, mouse and keyboard';$s.Save()")


def _register(exe, version):
    q = f'"{exe}"'
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY) as k:
        for name, val in {"DisplayName": APP, "DisplayVersion": version, "Publisher": "Victor Eluyera",
                          "DisplayIcon": str(exe), "InstallLocation": str(exe.parent),
                          "UninstallString": f"{q} --uninstall"}.items():
            winreg.SetValueEx(k, name, 0, winreg.REG_SZ, val)
        for name in ("NoModify", "NoRepair"):
            winreg.SetValueEx(k, name, 0, winreg.REG_DWORD, 1)
    # erepad:// link -> opens the installed app (used by the landing page's Launch button)
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, PROTOCOL_KEY) as k:
        winreg.SetValueEx(k, "", 0, winreg.REG_SZ, "URL:Erepad")
        winreg.SetValueEx(k, "URL Protocol", 0, winreg.REG_SZ, "")
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, PROTOCOL_KEY + r"\DefaultIcon") as k:
        winreg.SetValueEx(k, "", 0, winreg.REG_SZ, f"{exe},0")
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, PROTOCOL_KEY + r"\shell\open\command") as k:
        winreg.SetValueEx(k, "", 0, winreg.REG_SZ, f'{q} "%1"')


def install_and_launch(version, args):
    """If this copy isn't the installed one, install it (or update it) and start the
    installed copy. Returns True when this process should exit."""
    if not frozen() or running_from_install():
        return False
    exe = installed_exe()
    print(f"Installing {APP} {version}…")
    install_dir().mkdir(parents=True, exist_ok=True)
    try:
        shutil.copy2(sys.executable, exe)
    except PermissionError:
        print("Erepad is open already, so it was not replaced. Close it and run this again to update.")
    if exe.exists():
        _make_shortcuts(exe)
        _register(exe, version)
        print("Installed. You'll find Erepad in the Start menu and on your desktop.")
        subprocess.Popen([str(exe), *args], creationflags=CREATE_NEW_CONSOLE, cwd=str(exe.parent))
        return True
    return False


def _remove_key_tree(path):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path, 0, winreg.KEY_ALL_ACCESS) as k:
            while True:
                try:
                    sub = winreg.EnumKey(k, 0)
                except OSError:
                    break
                _remove_key_tree(path + "\\" + sub)
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, path)
    except FileNotFoundError:
        pass


def uninstall(ask=True):
    if ask and os.environ.get("EREPAD_NO_PROMPT") != "1":
        MB_YESNO, MB_ICONQUESTION, IDYES = 0x4, 0x20, 6
        if ctypes.windll.user32.MessageBoxW(None, "Remove Erepad from this computer?", "Erepad",
                                            MB_YESNO | MB_ICONQUESTION) != IDYES:
            return
    for d in _shortcut_dirs():
        (d / f"{APP}.lnk").unlink(missing_ok=True)
    _remove_key_tree(UNINSTALL_KEY)
    _remove_key_tree(PROTOCOL_KEY)
    folder = install_dir()
    if running_from_install():
        # can't delete the exe we are running from: let a helper do it once we exit
        subprocess.Popen(f'cmd /c ping -n 3 127.0.0.1 >nul & rmdir /s /q "{folder}"',
                         creationflags=CREATE_NO_WINDOW | DETACHED)
    else:
        shutil.rmtree(folder, ignore_errors=True)
    print("Erepad was removed.")
