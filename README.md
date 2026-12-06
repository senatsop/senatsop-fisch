# Senatsop Fisch

External computer-vision automation macro for Roblox Fisch featuring an OLED Dark minimalist dashboard, high-precision Perfect Cast & PD Fish control, **Auto Totem**, and **Auto Aquarium**.

> **Zero injection / memory reading:** uses external Win32 mouse/keyboard input and MSS/DXCAM screen capture only.

## Features
- **Perfect Cast & White-Hair Protection:** Velocity-band predictive release scaled to monitor resolution, pre-cast stationary white background masking, non-interfering red detection overlays, and screen-clamped prediction telemetry.
- **Smooth Click/Hold Fish Catch (`Line` & `Color`):** Full-frame edge/color tracking, EMA velocity smoothing (`5.0x` approach braking / `0.2x` tail damping), anti-chatter hysteresis + minimum hold/release dwell with instant dart bypass, edge-pinning, and OS mouse-state resync.
- **Shake Modes:** Supports **Circle** (Hough Circle Transform with blur pre-pass), **Pixel** (pure white pixel scan), and **Navigation** (single toggle + white-pixel gated `Enter`).
- **Auto Totem:** Supports Timer (default `65s` respecting cooldown) or Catches triggers via Hotbar slot or Inventory Search (`G` + search clear/type/equip).
- **Auto Aquarium:** Automates Claim + Fish Food buying/feeding across multiple cards and horizontal scrollbar slide-right & slide-back loops on a Timer or Catches schedule.

## Quick Start

### From Source
```bash
pip install -r requirements.txt
python main.py
```
Or double-click `run.bat`.

### Standalone Windows `.exe`
Run `dist/Senatsop Fisch.exe` directly (`Config.dat` is saved next to the executable).

### Default Hotkeys
- `F1`: Start / Stop Macro
- `F2`: Edit Fish & Shake Scan Areas
- `F3`: Exit

## Running Tests
```bash
python -m unittest discover -s tests -v
```
