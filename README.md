# Erepad

*Eré* means "play" in Yorùbá. Developed by **Victor Eluyera**.

Turn your phone into a game controller, mouse and keyboard for your Windows or Linux computer. No app to install on the phone: it runs in the phone's browser.

## Features

- **Game pad**: works as a real **Xbox controller**, so games see it like a normal pad
- **Up to 4 phones = 4 players**, each with its own controller
- **6 pad styles**: Xbox, PlayStation, Switch style, Retro, Fighter, Racing (with gas and brake pedals)
- **6 themes**, button size and see-through settings, a **drag-to-edit layout editor** and a left-handed swap
- **Wireless mouse**: laptop-style touchpad gestures, Left/Middle/Right buttons, scrolling
- **Keyboard**: type on the laptop from your phone, plus Ctrl/Alt/Shift, arrow keys and media keys
- **Game rumble** makes the phone vibrate (Android)
- **Motion controls**: tilt the phone like a steering wheel (or in any direction) to move the left stick, or point it as an **air mouse**. Turn it on in ⚙ settings: it opens a secure link (`https://<laptop>:8443`), and the browser warns once because the laptop signs its own certificate.
- **QR code** on the laptop to join instantly
- Reconnects on its own, and switches to the laptop hotspot or USB cable if Wi-Fi drops

## How to use

1. Download **Erepad.exe** from [Releases](../../releases) and double-click it.
   - The first time, Windows may say "Windows protected your PC". Click **More info → Run anyway** (the app isn't code-signed).
   - It installs a free driver (ViGEmBus) so Windows can see virtual Xbox controllers. Click **Yes** / **Next**.
   - If Windows Firewall asks, click **Allow** for private networks.
2. A page with a **QR code** opens on the laptop. Scan it with your phone camera.
3. Type your name and tap **Join**. Turn the phone sideways for the pad, or tap **🖱 Mouse**.

Phones must be on the **same Wi-Fi** as the laptop. For the most stable link, plug the phone into the laptop with a USB cable and turn on **USB tethering**.

### Linux

1. Download **Erepad-linux.tar.gz** from the website or [Releases](../../releases) and unpack it.
2. In a terminal in that folder run `./install.sh` (not with sudo). It asks for your password once to allow virtual controllers (`/dev/uinput`), and opens the firewall ports if ufw or firewalld is on.
3. Log out and back in if it asks, then start **Erepad** from the apps menu or type `erepad`.

Each phone shows up as a "Microsoft X-Box 360 pad", so Steam, SDL and most games map it automatically. Remove it with `~/.local/share/erepad/uninstall.sh`.

## Play on your TV

- **HDMI**: plug the PC into the TV and play as normal.
- **Steam Link**: stream from the PC to the Steam Link app on a smart TV; Erepad controllers work like real ones.
- **Xbox Remote Play** (Xbox app on the PC) and **Xbox Cloud Gaming / GeForce NOW** in the PC's browser also see Erepad as an Xbox controller.

## Run from source

```powershell
pip install -r requirements.txt
python server.py
```

## Build the .exe

```powershell
pip install pyinstaller -r requirements.txt
.\build.bat
```

This makes `dist\Erepad.exe` (about 14 MB).

## Build the Linux package

```powershell
python build_linux.py
```

This makes `dist/Erepad-linux.tar.gz` (the Python source, installer and phone page, about 50 KB).
