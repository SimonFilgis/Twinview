# Twinview

A Fedora desktop remote for two or three Samsung Tizen TVs. Drag cards into desk order, press 1–3 to select a screen or B for all, and use the arrow keys and Enter to navigate.

## Setup

Use Python 3 with PyQt6, PyGObject, websocket-client and the Linux ip utility. The optional watcher uses systemd, logind and DRM sysfs.

1. Place the project at `~/.local/share/twinview` for the supplied service.
2. Copy `screens.example.json` to `screens.json`. Keep the two slot IDs. Enter each TV's IPv4 address and Wi-Fi MAC as twelve hexadecimal digits. Slot 116 starts on the left.
3. Enable IP Remote and Power On with Mobile on the TVs. Run `python3 remote.py` and press Info for each screen. Approve Linux Desktop on each TV. Use + to add a third TV.
4. Run `python3 follow.py --check` and confirm the connector mapping before enabling the watcher. The default assumes DP-1 and DP-2 and recognizes USB adapter 25a4:9311. Adjust hardware() and plan() for other docks.

To run the watcher at graphical login, from the project directory:

```sh
install -Dm644 twinview-follow.service ~/.config/systemd/user/twinview-follow.service
systemctl --user daemon-reload
systemctl --user enable --now twinview-follow.service
```

Uncheck **Follow Fedora displays** to pause automation. To stop the service entirely, run `systemctl --user disable --now twinview-follow.service`.

Use on a trusted LAN. The TV WebSocket accepts self-signed certificates. Keep pairing tokens and screens.json private. Samsung power reports can be stale. The watcher also checks the media renderer before toggling power. Deep standby wake depends on TV network availability.

## Taskbar power menu

On KDE, install the quick launcher from the application directory and pin **Twinview Power** to your task manager.

```sh
mkdir -p "$HOME/.local/share/applications"
sed "s|@BASE@|$PWD|g" local.twinview.Quick.desktop.in > "$HOME/.local/share/applications/local.twinview.Quick.desktop"
```

Select **Power off all TVs** to request standby for every configured screen. Twinview checks the reported state before sending a power key. Screens with conflicting readings are left alone. **Wake all TVs** requests power on. Closing the window keeps the remote in the system tray. Right-click the tray icon for the same commands or to quit.

**Autostart at login** starts the remote in the tray. It defaults to off and is independent of the Fedora display watcher. The quick menu uses XWayland for pointer positioning when available.
