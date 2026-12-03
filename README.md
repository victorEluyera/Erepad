# Erepad

*Eré* means "play" in Yorùbá. Developed by **Victor Eluyera**.

Turn your phone into a game controller, mouse and keyboard for your Windows laptop. No app to install on the phone: it runs in the phone's browser.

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

This makes `dist\Erepad.exe` (about 11 MB).
