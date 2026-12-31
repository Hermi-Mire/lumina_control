# Lumina Control v0.9.0 Release Notes

> 🌐 **English** | [简体中文 Release Notes](RELEASE_NOTES.md)

**Lumina Control** is a cross-GPU multi-display brightness and scientific eye-care control center for **Windows 10/11 & macOS**. It unifies heterogeneous GPU displays, non-DDC/CI external monitors, and MacBook/external displays inside one lightweight tray/menu-bar panel.

---

## ✨ Highlights in v0.9.0

### 0. Native macOS Support (Apple Silicon & Intel) + Automated Dual-OS Releases (NEW!)
- **Apple Native Backlight (`DisplayServices` / `CoreDisplay`)**: Hardware backlight control for MacBook Retina, iMac, and Apple Displays with zero extra dependencies.
- **Per-Display CoreGraphics Gamma LUT**: Stepless software dimming and 6500K–2700K eye-care warmth on any external macOS display, with ColorSync auto-restore on exit.
- **Native macOS UX**: Top menu-bar popover (`LSUIElement=True`), LaunchAgent login autostart, CoreGraphics idle tracking for 20-20-20 breaks, Finder log reveal, and global Open-Meteo + offline NOAA solar curves (works worldwide, including Southern Hemisphere cities like Sydney).
- **Automated Dual-Platform CI/CD**: Pushing a `v*` tag automatically runs the full test suite and builds both Windows portable `.zip` and macOS `.dmg`/`.zip` via GitHub Actions.

### 1. Multi-GPU Stability, Imperceptible Glide & Gamma Self-Heal
- **Zero-Contention Single-Monitor DDC/CI**: Runtime hardware brightness writes now target only the specific monitor's `HMONITOR` directly via `dxva2`, avoiding WMI COM churn and cross-GPU physical monitor enumeration.
- **Atomic Coalesced Gamma LUT Writes**: Display-driver calls are serialized globally; simultaneous brightness + eye-care updates coalesce into a single `SetDeviceGammaRamp` call (20Hz capped, byte-identical LUT deduplication).
- **OS/GPU Reset Self-Heal (Flicker-Free)**: Listens for Win32 `WM_DISPLAYCHANGE` / `WM_POWERBROADCAST` events and runs a lightweight 12s read-only Gamma check to restore brightness & warmth if Windows or a GPU driver resets the LUT — while automatically skipping monitors mid-glide to eliminate startup flicker.
- **Imperceptible Adaptive Glide**: Scientific & scheduled brightness/warmth changes glide smoothly at a configurable max slew rate (default `1.2%/s`, adjustable `0.5%–10%/s`), eliminating visible staircase steps while keeping manual sliders/hotkeys snappy (`120ms`).

### 2. Live Bilingual Interface (Simplified Chinese & English)
- Defaults to Simplified Chinese (`简体中文`) with instant, restart-free switching to **English** in **Settings → Smooth & General → Language** across the flyout, settings pages, tray menu, hotkeys, OSD, first-run wizard, and live adaptive telemetry.

### 3. Cross-GPU Unified Control, Calibration & Seamless Backend Switching
- Automatic per-monitor backend failover: `WMI → DDC/CI → AMD ADL → Gamma Ramp → Click-Through Overlay`.
- Real EDID model detection, custom monitor renaming, hiding, seamless live backend switching (preserving current brightness & color temperature), and **per-monitor 3-point Brightness Balance Curves** (0% / 50% / 100%).

### 4. Research-Backed Scientific Adaptive Lighting & Per-Monitor Eye Care
- **Ambient Light**: Silverstein & Merrifield (1988) + ISO 9241-303 powered by free, zero-key global **Open-Meteo** solar radiation & cloud cover with automatic offline **NOAA** fallback.
- **Circadian Rhythm**: Brown et al. (2022, *PLOS Biology*) & CIE S 026:2018 pre-sleep dimming and warmth (6500K–2700K), with an independent **Automatic Color Temperature** checkbox and **Scientific Modulation Strength (0%–100%)** slider.
- **Digital Eye Strain**: Active screen-time tracking via `GetLastInputInfo` (resets after 3 min idle) + optional 8s **20-20-20** eye-break toast.
- **Per-Monitor Eye Care**: Expandable split sliders in the flyout, one-click pause/resume (6500K), and automatic restoration on exit.
- **Privacy-First City Setup**: Optional one-time city-name prompt on first launch (public city-center coordinates only; zero GPS or IP geolocation).
- **Extras**: Direct key-capture global hotkeys with conflict checks, spatial arrow-key (`←/→`) & digit (`0`/`1–9`) monitor selection, tray-icon hover wheel dimming, non-admin HKCU autostart, and one-click sanitized log bundling for GitHub Issues.

---

## 📦 Installation (Windows & macOS)

### Windows 10 / 11 (64-bit)
1. Download **`LuminaControl-windows-portable.zip`** from the Assets section below.
2. Extract to any writable folder (avoid protected `C:\Program Files`) and run **`LuminaControl.exe`**.
3. Optional: Switch to English in **设置 (Settings) → 平滑与通用 → Language → English**.

### macOS (Apple Silicon M1–M4)
1. Download **`LuminaControl-macos-arm64.dmg`** (or `.zip`) and drag **`LuminaControl.app`** into `/Applications`.
2. Because this open-source build is ad-hoc signed, if macOS Gatekeeper warns on first launch, run once in Terminal:
   ```bash
   xattr -cr /Applications/LuminaControl.app
   ```
3. Launch from Applications — the sun-halo icon appears in the top menu bar. Switch UI language to English anytime in Settings.

---

## 💡 Hardware Note (Legacy GPUs / Non-DDC Monitors)
- On GPUs or adapters where the driver blocks DDC/CI (e.g., AMD Radeon RX550), Lumina Control automatically uses **Gamma Software Dimming**, which scales luminance within the monitor's current physical OSD setting. Set that display's physical OSD brightness comfortably high (e.g., 70%–100%) for the widest dimming range.

Full history: [CHANGELOG.md](CHANGELOG.md)
