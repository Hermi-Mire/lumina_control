# Lumina Control

<p align="center">
  <a href="README.md">简体中文</a> | <strong>English</strong>
</p>

<p align="center">
  <strong>Cross-GPU Multi-Display Brightness & Scientific Eye-Care Control Center for Windows & macOS</strong><br/>
  Unify hardware DDC/CI monitors and non-DDC/CI heterogeneous-GPU displays in one lightweight tray panel, with research-backed adaptive lighting, imperceptible transitions, and per-monitor eye-care warmth.
</p>

<p align="center">
  <img alt="Platform" src="https://img.shields.io/badge/Platform-Windows%2010%2F11%20%7C%20macOS-0078D6"/>
  <img alt="Python" src="https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white"/>
  <img alt="GUI" src="https://img.shields.io/badge/GUI-PySide6-41CD52?logo=qt&logoColor=white"/>
  <img alt="Version" src="https://img.shields.io/badge/Version-0.9.0-4E9CFF"/>
  <img alt="License" src="https://img.shields.io/badge/License-MIT-green"/>
</p>

---

## Why Lumina Control?

Many desktop setups drive multiple monitors across **heterogeneous GPUs** (for example, an integrated Intel UHD GPU plus a discrete AMD Radeon RX550) or through video adapters/cables that block DDC/CI. Pure DDC/CI utilities such as Twinkle Tray mark those secondary displays as unsupported, making unified multi-monitor control impossible.

**Lumina Control** automatically selects the best control backend for every display and focuses on multi-GPU stability and visual comfort:

- **Single-Panel Cross-GPU Control**: Manage laptop panels (WMI), hardware-backlight external monitors (direct single-monitor `dxva2` DDC/CI), and non-DDC/CI displays (per-monitor 16-bit Gamma LUT or click-through Overlay) together.
- **Dual-Speed Smooth Transitions**: Crisp `120ms` exponential ease-out for manual sliders, hotkeys, and tray-wheel scrolling; **imperceptible slow glide (default `1.2%/s`, configurable)** for scientific/scheduled adjustments so your eyes never see stepped drops.
- **Research-Backed Adaptive Lighting**: Combines live global solar radiation & cloud cover (free, no-key Open-Meteo API with offline NOAA solar fallback), circadian rhythm protection, and continuous screen-usage tracking — paired with per-monitor **3-point Brightness Balance Curves** and an independent color-temperature toggle.
- **Cross-GPU Per-Monitor Eye Care**: Smooth 6500K–2700K warmth globally or independently per monitor, with one-click pause/resume and automatic restoration on exit.
- **Multi-GPU Stability & Gamma Self-Heal**: Serialized display-driver access, coalesced atomic brightness+warmth LUT writes, and automatic recovery if Windows or a GPU driver resets the Gamma ramp.
- **Live Bilingual UI & Portable Build**: Defaults to Simplified Chinese (`简体中文`) with instant, restart-free switching to **English** in Settings. Zero-dependency portable `.zip` (~29 MB).

---

## Key Features

### 1. Multi-GPU Backends & Brightness Balance
| Backend | How It Works | Typical Use Case |
| :--- | :--- | :--- |
| **WMI** | Windows laptop backlight driver API | Built-in laptop displays |
| **DDC/CI** | Direct single-monitor `dxva2` VCP `0x10` over display cable I²C (no cross-GPU scanning) | Modern desktop monitors |
| **AMD ADL** | Native AMD Display Library DDC probe (cleanly releases handle if driver blocks DDC/CI) | Supported AMD GPU setups |
| **Gamma Ramp (Software)** | Per-monitor Win32 `SetDeviceGammaRamp` 16-bit RGB LUT with dimming + color temperature | Legacy GPUs (e.g., RX550) or adapters lacking DDC/CI |
| **Overlay (Fallback)** | Topmost click-through translucent dark overlay | Locked/virtual drivers rejecting both DDC/CI and Gamma |

> **Tip for Gamma Software Dimming**: Gamma scales down brightness within your monitor's current hardware OSD ceiling. Set that monitor's physical OSD brightness to a comfortable high level (e.g., 70%–100%), then let Lumina Control handle stepless dimming seamlessly.

- Reads real **EDID model names** from the Windows Registry (so dual identical monitors are cleanly distinguished).
- Supports **custom renaming**, **hiding**, seamless **live backend switching** (preserving current brightness & eye care), and **per-monitor 3-point Brightness Balance Curves** (0% / 50% / 100% output mapping).

### 2. Scientific Adaptive Lighting & Authoritative References
- **Per-Monitor Balance Curve + Modulation Strength**: Calibrate each panel's hardware brightness once in *Displays & Calibration*, then adjust **Scientific Modulation Strength (0%–100%)** and independently toggle **Automatic Color Temperature** on or off.
- **Custom 24h Schedule**: Add any number of keyframes with smooth cyclic cosine interpolation across midnight.
- **Polite Manual Override**: Any manual slider/hotkey tweak pauses automatic takeover (default 30 min) with one-click resume in the flyout.
- **Privacy-First City Setup**: Never reads device GPS or IP geolocation — looks up public city-center coordinates strictly from a city name you enter (skippable on first run).

#### Scientific Foundations
1. **Ambient Illuminance Adaptation**:
   - Silverstein, L. D., & Merrifield, R. M. (1988). *The ABC's of Automatic Brightness Control*. SPIE ($L = k \cdot E^c$, $c \approx 0.35$).
   - **ISO 9241-303:2011** 500 lx office reference illuminance, driven by global [Open-Meteo](https://open-meteo.com/) solar shortwave radiation & cloud cover (15-min cache) with automatic offline **NOAA solar elevation** fallback.
2. **Circadian Rhythm & Evening Warmth**:
   - Brown, T. M., Brainard, G. C., Cajochen, C., et al. (2022). *Recommendations for daytime, evening, and nighttime indoor light exposure to best support physiology, sleep, and wakefulness in healthy adults*. **PLOS Biology**, 20(3): e3001571.
   - **CIE S 026:2018** / **ISO/TR 9241-610:2022**: Bright neutral daylight (≥250 lx melanopic EDI) transitioning smoothly ≥3 hours before bedtime toward dim warm light (3400K–2700K, ≤10 lx melanopic EDI).
3. **Digital Eye Strain Mitigation**:
   - Sheppard, A. L., & Wolffsohn, J. S. (2018). *Digital eye strain: prevalence, measurement and amelioration*. **BMJ Open Ophthalmology**, 3(1): e000146.
   - Tracks uninterrupted active screen time via Win32 `GetLastInputInfo` (auto-resets after 3 min idle) for gentle fatigue dimming and optional 8-second **20-20-20** eye-break reminders.

### 3. Ergonomic Controls & Default Shortcuts
| Shortcut | Action |
| :--- | :--- |
| `Ctrl + Alt + ↑` | Increase brightness (hold for continuous dimming) |
| `Ctrl + Alt + ↓` | Decrease brightness (hold for continuous dimming) |
| `Ctrl + Alt + B` | Show / hide dimming flyout |
| Hover tray icon + Mouse wheel | Stepless global dimming with floating OSD pill |

Inside the open flyout: `←` / `→` selects displays by physical desktop layout, `0` selects All Displays, `1`–`9` picks a monitor directly, `↑` / `↓` adjusts brightness, and `Esc` closes the panel.

---

## Extensible Plugin Interfaces (PR-Friendly)

Zero-dependency extension interfaces are reserved for community contributions:

| Interface | Module | Purpose |
| :--- | :--- | :--- |
| `InputProvider` | `src/lumina_control/input/base.py` | USB HID rotary knobs (Surface Dial, QMK), MIDI controllers |
| `AmbientLightProvider` | `src/lumina_control/adaptive/weather.py` | Hardware ALS / USB lux sensors (BH1750, VEML7700) |
| `SmartHomeProvider` | `src/lumina_control/extensions/smart_home.py` | Desk-lamp/room sync (built-in `WebhookSmartHomeProvider` for Home Assistant / Mi Home / HomeKit / HarmonyOS) |
| `VisionWellnessProvider` | `src/lumina_control/extensions/vision_wellness.py` | Optional future local camera posture / viewing-distance / blink alerts |

---

## Quick Start (Portable ZIP & Source)

### Portable Release (Windows & macOS, No Python Required)
- **Windows 10 / 11**: Download `LuminaControl-windows-portable.zip` from [GitHub Releases](https://github.com/Hermi-Mire/lumina_control/releases), extract, and run **`LuminaControl.exe`**.
- **macOS (Apple Silicon M1–M4)**: Download `LuminaControl-macos-arm64.dmg` (or `.zip`), drag **`LuminaControl.app`** into `/Applications`. Because open-source builds are ad-hoc signed, if macOS Gatekeeper warns on first launch, run once in Terminal:
  ```bash
  xattr -cr /Applications/LuminaControl.app
  ```
- **Switch to English UI**: Open **设置 (Settings) → 平滑与通用 → 界面语言 / Language → English** (applies immediately without restart).

### Run from Source & Build Portable Bundle
```powershell
git clone https://github.com/Hermi-Mire/lumina_control.git
cd lumina_control

python -m venv .venv
.\.venv\Scripts\pip.exe install -e ".[dev,packaging]"

# Run unit tests
.\.venv\Scripts\pytest.exe -v

# Launch GUI
.\.venv\Scripts\python.exe -m lumina_control

# Build portable bundle (dist\LuminaControl\ and dist\LuminaControl-portable.zip)
powershell -ExecutionPolicy Bypass -File .\packaging\build_portable.ps1
```

---

## Feedback, Release Notes & License

- **One-Click Diagnostics & Issue Reporting**: Open *Settings → About & Feedback* and click **Bundle Logs & Open GitHub Issue** to package logs, multi-GPU diagnostics, and sanitized config.
- **Documentation**: [English Release Notes](RELEASE_NOTES_EN.md) · [简体中文 Release Notes](RELEASE_NOTES.md) · [Changelog](CHANGELOG.md)
- **License**: Released under the [MIT License](LICENSE).
- <a id="sponsor"></a>If Lumina Control makes your multi-display setup more comfortable, consider giving the repo a **Star**!
