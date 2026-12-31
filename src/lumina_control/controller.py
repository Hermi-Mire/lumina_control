"""Unified multi-GPU display manager with EDID naming, calibration, smooth transitions, and failover."""

from __future__ import annotations

import logging
import sys
import threading
from typing import Callable, Dict, List, Optional, Sequence

from .adaptive.engine import eye_care_strength_to_kelvin
from .backends.amd_adl import AmdAdlBackend
from .backends.base import BrightnessBackend
from .backends.edid_parser import parse_edid_monitor_name
from .backends.gamma_backend import GammaRampBackend
from .backends.macos_backend import MacBuiltInBackend, MacGammaBackend, enumerate_macos_displays
from .backends.overlay_backend import OverlayBackend, OverlayHook
from .backends.sbc_backend import DdcCiBackend, WmiBackend, query_sbc_monitors
from .backends.win_enum import enumerate_windows_displays
from .config import AppConfig, ConfigStore, MonitorCalibration
from .i18n import L
from .models import BackendKind, MonitorInfo, RawWinDisplay
from .transition import SmoothTransitionEngine

_logger = logging.getLogger(__name__)

BACKEND_PRIORITY: tuple[BackendKind, ...] = (
    BackendKind.WMI,
    BackendKind.MAC_BUILTIN,
    BackendKind.DDC_CI,
    BackendKind.AMD_ADL,
    BackendKind.GAMMA,
    BackendKind.OVERLAY,
)


def default_display_enumerator() -> List[RawWinDisplay]:
    """Select native display enumerator for the active OS."""
    if sys.platform == "darwin":
        return enumerate_macos_displays()
    return enumerate_windows_displays()

# Listener called when brightness changes programmatically (e.g. hotkeys / tray wheel / adaptive)
BrightnessListener = Callable[[Dict[str, int], str], None]
EyeCareListener = Callable[[int, bool, str], None]

_EYE_CARE_PREFIX = "__eye_care__:"
_EYE_CARE_STATE_PREFIX = "__eye_care_state__:"


def match_sbc_info(
    win_displays: Sequence[RawWinDisplay],
    sbc_infos: Sequence[dict],
) -> Dict[str, dict]:
    """Match Win32 display topology entries to screen_brightness_control metadata."""
    matched: Dict[str, dict] = {}
    used_indices: set[int] = set()

    # Pass 1: exact UID match
    for wd in win_displays:
        if not wd.uid:
            continue
        for idx, sinfo in enumerate(sbc_infos):
            if idx in used_indices:
                continue
            s_uid = sinfo.get("uid")
            if s_uid is not None and str(s_uid) == str(wd.uid):
                matched[wd.device_name] = sinfo
                used_indices.add(idx)
                break

    # Pass 2: serial / instance match
    for wd in win_displays:
        if wd.device_name in matched:
            continue
        for idx, sinfo in enumerate(sbc_infos):
            if idx in used_indices:
                continue
            serial = str(sinfo.get("serial") or "")
            if serial and (serial in wd.device_id or serial in wd.instance_id):
                matched[wd.device_name] = sinfo
                used_indices.add(idx)
                break

    # Pass 3: positional fallback when unmatched counts match 1-to-1
    remaining_wd = [wd for wd in win_displays if wd.device_name not in matched]
    remaining_sbc = [s for idx, s in enumerate(sbc_infos) if idx not in used_indices]
    if remaining_wd and len(remaining_wd) == len(remaining_sbc):
        for wd, sinfo in zip(remaining_wd, remaining_sbc):
            matched[wd.device_name] = sinfo

    return matched


class DisplayManager:
    """Central facade for discovering and controlling displays across heterogeneous GPUs."""

    def __init__(
        self,
        *,
        config_store: Optional[ConfigStore] = None,
        win_enumerator: Callable[[], List[RawWinDisplay]] = default_display_enumerator,
        sbc_querier: Callable[[], List[dict]] = query_sbc_monitors,
        backends: Optional[Dict[BackendKind, BrightnessBackend]] = None,
        overlay_hook: Optional[OverlayHook] = None,
        enable_async_worker: bool = True,
    ) -> None:
        self.config_store = config_store or ConfigStore()
        self._win_enumerator = win_enumerator
        self._sbc_querier = sbc_querier

        if backends is not None:
            self._backends = dict(backends)
        else:
            overlay = OverlayBackend(hook=overlay_hook)
            if sys.platform == "darwin":
                self._backends = {
                    BackendKind.MAC_BUILTIN: MacBuiltInBackend(),
                    BackendKind.GAMMA: MacGammaBackend(),
                    BackendKind.OVERLAY: overlay,
                }
            else:
                self._backends = {
                    BackendKind.WMI: WmiBackend(),
                    BackendKind.DDC_CI: DdcCiBackend(),
                    BackendKind.AMD_ADL: AmdAdlBackend(),
                    BackendKind.GAMMA: GammaRampBackend(),
                    BackendKind.OVERLAY: overlay,
                }

        self._monitors: Dict[str, MonitorInfo] = {}
        self._monitor_order: List[str] = []
        self._lock = threading.RLock()
        self._listeners: List[BrightnessListener] = []
        self._eye_care_listeners: List[EyeCareListener] = []
        self._eye_care_strength: int = self.config.eye_care.strength
        self._eye_care_paused: bool = self.config.eye_care.paused

        tr = self.config.transition
        self._transition = SmoothTransitionEngine(
            self._apply_output_now,
            enabled=tr.enabled,
            time_constant_sec=tr.time_constant_sec,
            ddc_interval_ms=tr.ddc_interval_ms,
            start_worker=enable_async_worker,
        )

    @property
    def config(self) -> AppConfig:
        return self.config_store.config

    @property
    def overlay_backend(self) -> Optional[OverlayBackend]:
        b = self._backends.get(BackendKind.OVERLAY)
        return b if isinstance(b, OverlayBackend) else None

    def set_overlay_hook(self, hook: Optional[OverlayHook]) -> None:
        ob = self.overlay_backend
        if ob is not None:
            ob.set_hook(hook)

    def add_brightness_listener(self, listener: BrightnessListener) -> None:
        if listener not in self._listeners:
            self._listeners.append(listener)

    def add_eye_care_listener(self, listener: EyeCareListener) -> None:
        if listener not in self._eye_care_listeners:
            self._eye_care_listeners.append(listener)

    def _notify_listeners(self, updated: Dict[str, int], source: str) -> None:
        for fn in list(self._listeners):
            try:
                fn(updated, source)
            except Exception as exc:
                _logger.debug("Brightness listener error: %r", exc)

    def _notify_eye_care_listeners(self, source: str) -> None:
        for fn in list(self._eye_care_listeners):
            try:
                fn(self._eye_care_strength, self._eye_care_paused, source)
            except Exception as exc:
                _logger.debug("Eye-care listener error: %r", exc)

    @property
    def eye_care_strength(self) -> int:
        return self._eye_care_strength

    @property
    def eye_care_paused(self) -> bool:
        return self._eye_care_paused

    @property
    def current_kelvin(self) -> int:
        return 6500 if self._eye_care_paused else eye_care_strength_to_kelvin(self._eye_care_strength)

    def _adaptive_glide_params(self, source: str) -> tuple[Optional[float], Optional[float]]:
        """Return slow, imperceptible (tau, max_rate_per_sec) for adaptive auto-adjustments."""
        if source != "adaptive":
            return None, None
        rate = max(0.3, min(15.0, float(self.config.transition.adaptive_fade_rate)))
        tau = max(1.2, min(8.0, 4.2 / max(0.4, rate)))
        return tau, rate

    def set_monitor_eye_care(
        self,
        monitor_id: str,
        strength: int,
        *,
        async_dispatch: bool = True,
        instant: bool = False,
        source: str = "ui",
        save: bool = True,
    ) -> bool:
        """Set eye-care warmth intensity [0..100] independently for a single monitor."""
        clamped = max(0, min(100, int(round(strength))))
        with self._lock:
            mon = self._monitors.get(monitor_id)
            if mon is None:
                return False
            mon.eye_care_strength = clamped
            if clamped > 0 and self._eye_care_paused and source == "ui":
                self._eye_care_paused = False
                self.config.eye_care.paused = False
            saved = self.config.get_monitor_settings(mon.stable_key)
            saved.eye_care_strength = clamped
            # Update global average eye-care readout
            visible = [m for m in self._monitors.values() if not m.hidden] or list(self._monitors.values())
            self._eye_care_strength = int(round(sum(m.eye_care_strength for m in visible) / max(1, len(visible))))
            self.config.eye_care.strength = self._eye_care_strength
            target_val = 0.0 if self._eye_care_paused else float(clamped)

        track_id = f"{_EYE_CARE_PREFIX}{monitor_id}"
        tau_ov, rate_cap = self._adaptive_glide_params(source)
        if async_dispatch and self._transition._worker is not None:
            self._transition.set_target(
                track_id,
                target_val,
                is_hardware=False,
                instant=instant,
                tau_override=tau_ov,
                max_rate_per_sec=rate_cap,
            )
            ok = True
        else:
            ok = self._apply_monitor_eye_care_now(monitor_id, target_val)
            self._transition.sync_monitor(track_id, target_val, is_hardware=False)

        if save:
            self.config_store.save()
        if source != "ui":
            self._notify_eye_care_listeners(source)
        return ok

    def set_eye_care_strength(
        self,
        strength: int,
        *,
        async_dispatch: bool = True,
        instant: bool = False,
        source: str = "ui",
        save: bool = True,
    ) -> None:
        """Set global eye-care warmth intensity [0..100] across all displays regardless of GPU."""
        clamped = max(0, min(100, int(round(strength))))
        with self._lock:
            self._eye_care_strength = clamped
            if clamped > 0 and self._eye_care_paused and source == "ui":
                self._eye_care_paused = False
            self.config.eye_care.strength = clamped
            self.config.eye_care.paused = self._eye_care_paused
            target_val = 0.0 if self._eye_care_paused else float(clamped)
            mids = list(self._monitor_order)
            for mid in mids:
                mon = self._monitors.get(mid)
                if mon is not None:
                    mon.eye_care_strength = clamped
                    self.config.get_monitor_settings(mon.stable_key).eye_care_strength = clamped

        tau_ov, rate_cap = self._adaptive_glide_params(source)
        for mid in mids:
            track_id = f"{_EYE_CARE_PREFIX}{mid}"
            if async_dispatch and self._transition._worker is not None:
                self._transition.set_target(
                    track_id,
                    target_val,
                    is_hardware=False,
                    instant=instant,
                    tau_override=tau_ov,
                    max_rate_per_sec=rate_cap,
                )
            else:
                self._apply_monitor_eye_care_now(mid, target_val)
                self._transition.sync_monitor(track_id, target_val, is_hardware=False)

        if save:
            self.config_store.save()
        if source != "ui":
            self._notify_eye_care_listeners(source)

    def set_eye_care_paused(
        self,
        paused: bool,
        *,
        async_dispatch: bool = True,
        source: str = "ui",
        save: bool = True,
    ) -> None:
        """Temporarily pause/resume eye-care color filter (instant 6500K for color-accurate work)."""
        with self._lock:
            self._eye_care_paused = bool(paused)
            self.config.eye_care.paused = self._eye_care_paused
            targets = [
                (mid, 0.0 if self._eye_care_paused else float(self._monitors[mid].eye_care_strength))
                for mid in self._monitor_order
                if mid in self._monitors
            ]

        for mid, target_val in targets:
            track_id = f"{_EYE_CARE_PREFIX}{mid}"
            if async_dispatch and self._transition._worker is not None:
                self._transition.set_target(track_id, target_val, is_hardware=False)
            else:
                self._apply_monitor_eye_care_now(mid, target_val)
                self._transition.sync_monitor(track_id, target_val, is_hardware=False)

        if save:
            self.config_store.save()
        if source != "ui":
            self._notify_eye_care_listeners(source)

    def _apply_monitor_eye_care_now(self, monitor_id: str, effective_strength: float) -> bool:
        """Apply correlated color temperature to one monitor via per-monitor GDI Gamma Ramp."""
        with self._lock:
            mon = self._monitors.get(monitor_id)
        if mon is None:
            return False

        kelvin = eye_care_strength_to_kelvin(effective_strength)
        mon.color_temp_k = kelvin
        gb = self._backends.get(BackendKind.GAMMA)
        if not isinstance(gb, GammaRampBackend):
            return False
        if BackendKind.GAMMA not in mon.available_backends:
            return True

        if mon.active_backend == BackendKind.GAMMA:
            b_out = mon.calibration.map_input_to_output(mon.brightness)
            return gb.apply(mon.device_name, brightness=b_out, kelvin=kelvin)

        # Hardware-backlight monitor: apply pure color-temp filter without extra dimming
        if kelvin >= 6500:
            gb.reset_monitor(mon.device_name)
            return True
        return gb.apply(mon.device_name, brightness=100.0, kelvin=kelvin)

    def refresh(self) -> List[MonitorInfo]:
        """Re-enumerate displays across all GPUs, parse EDID names, and apply saved settings."""
        win_displays = self._win_enumerator()
        sbc_infos = self._sbc_querier()
        sbc_map = match_sbc_info(win_displays, sbc_infos)

        for kind in (BackendKind.WMI, BackendKind.DDC_CI):
            backend = self._backends.get(kind)
            if isinstance(backend, (WmiBackend, DdcCiBackend)):
                backend.clear_bindings()

        monitors: List[MonitorInfo] = []
        raw_name_counts: Dict[str, int] = {}

        for wd in win_displays:
            sinfo = sbc_map.get(wd.device_name)
            edid_name = parse_edid_monitor_name(sinfo.get("edid")) if sinfo else None
            fallback_name = (
                (sinfo.get("name") if sinfo else None)
                or wd.monitor_string
                or wd.device_name
            ).strip()
            raw_name = edid_name or fallback_name
            raw_name_counts[raw_name] = raw_name_counts.get(raw_name, 0) + 1

            serial = str(sinfo.get("serial")) if sinfo and sinfo.get("serial") else None
            uid = wd.uid or (str(sinfo.get("uid")) if sinfo and sinfo.get("uid") else None)

            # Stable persistent key across restarts / GPU display index shifts
            if serial:
                stable_key = f"serial:{serial}"
            elif uid:
                stable_key = f"uid:{uid}"
            elif wd.instance_id:
                stable_key = f"inst:{wd.instance_id}"
            else:
                stable_key = f"dev:{wd.device_name}"

            id_parts = [wd.device_name, stable_key]
            monitor_id = "|".join(id_parts)

            saved = self.config.get_monitor_settings(stable_key)
            mon_ec = (
                saved.eye_care_strength
                if saved.eye_care_strength is not None
                else self._eye_care_strength
            )
            mon = MonitorInfo(
                monitor_id=monitor_id,
                stable_key=stable_key,
                display_name=raw_name,
                raw_name=raw_name,
                gpu_name=wd.gpu_name,
                device_name=wd.device_name,
                rect=wd.rect,
                is_primary=wd.is_primary,
                serial=serial,
                uid=uid,
                instance_id=wd.instance_id,
                manufacturer=sinfo.get("manufacturer") if sinfo else None,
                edid_name=edid_name,
                custom_name=saved.custom_name,
                hidden=saved.hidden,
                eye_care_strength=mon_ec,
                color_temp_k=6500 if self._eye_care_paused else eye_care_strength_to_kelvin(mon_ec),
                calibration=MonitorCalibration(
                    min_output=saved.calibration.min_output,
                    max_output=saved.calibration.max_output,
                    mid_output=saved.calibration.mid_output,
                ),
            )

            if sinfo is not None:
                for kind in (BackendKind.WMI, BackendKind.DDC_CI):
                    backend = self._backends.get(kind)
                    if isinstance(backend, (WmiBackend, DdcCiBackend)):
                        backend.register_binding(monitor_id, sinfo)

            available: List[BackendKind] = []
            for kind in BACKEND_PRIORITY:
                backend = self._backends.get(kind)
                if backend is None:
                    continue
                try:
                    ok = backend.supports(mon)
                except Exception as exc:
                    ok = False
                    mon.diagnostic_notes.append(f"{kind.value}: probe error ({exc!r})")
                if ok:
                    available.append(kind)
                elif kind == BackendKind.DDC_CI and sinfo is not None:
                    mon.diagnostic_notes.append("ddc_ci: 无响应，已自动跳过")
                elif kind == BackendKind.AMD_ADL and (
                    "amd" in mon.gpu_name.lower() or "radeon" in mon.gpu_name.lower()
                ):
                    mon.diagnostic_notes.append("amd_adl: 驱动未开放 DDC/CI，已自动降级")

            if not available:
                available.append(BackendKind.OVERLAY)

            mon.available_backends = available

            # Honor user's preferred backend if still available
            chosen = available[0]
            if saved.preferred_backend:
                for cand in available:
                    if cand.value == saved.preferred_backend:
                        chosen = cand
                        break
            mon.active_backend = chosen

            # Read current physical/backend output and inverse-map to logical brightness
            active_impl = self._backends.get(mon.active_backend)
            initial_out = active_impl.get_brightness(mon) if active_impl else None
            actual_out = 100.0 if initial_out is None else float(max(0, min(100, int(initial_out))))
            logical = int(round(mon.calibration.map_output_to_input(actual_out)))
            mon.brightness = max(0, min(100, logical))

            self._transition.sync_monitor(
                mon.monitor_id, actual_out, mon.active_backend.is_hardware
            )
            eff_ec = 0.0 if self._eye_care_paused else float(mon.eye_care_strength)
            self._transition.sync_monitor(
                f"{_EYE_CARE_PREFIX}{mon.monitor_id}", eff_ec, is_hardware=False
            )
            monitors.append(mon)

        # Resolve final display_name: custom_name > disambiguated EDID/model name
        seen_names: Dict[str, int] = {}
        for mon in monitors:
            if mon.custom_name.strip():
                mon.display_name = mon.custom_name.strip()
            elif raw_name_counts.get(mon.raw_name, 0) > 1:
                seen_names[mon.raw_name] = seen_names.get(mon.raw_name, 0) + 1
                suffix = f"#{seen_names[mon.raw_name]}"
                if mon.serial:
                    suffix += f" ({mon.serial[-4:]})"
                mon.display_name = f"{mon.raw_name} {suffix}"
            else:
                mon.display_name = mon.raw_name

        with self._lock:
            self._monitors = {m.monitor_id: m for m in monitors}
            self._monitor_order = [m.monitor_id for m in monitors]
        valid_tracks = set(self._monitor_order) | {f"{_EYE_CARE_PREFIX}{mid}" for mid in self._monitor_order}
        self._transition.remove_missing(valid_tracks)

        # Re-apply saved per-monitor eye-care warmth on startup/refresh if active
        if not self._eye_care_paused:
            for mon in monitors:
                if mon.eye_care_strength > 0:
                    self._apply_monitor_eye_care_now(mon.monitor_id, float(mon.eye_care_strength))

        # Release AMD ADL session immediately when no monitor uses it (prevents legacy driver quirks)
        adl = self._backends.get(BackendKind.AMD_ADL)
        if isinstance(adl, AmdAdlBackend):
            adl.release_if_unused()

        return self.list_monitors(include_hidden=True)

    def list_monitors(self, *, include_hidden: bool = False) -> List[MonitorInfo]:
        with self._lock:
            all_mons = [
                self._monitors[mid] for mid in self._monitor_order if mid in self._monitors
            ]
            if include_hidden:
                return all_mons
            visible = [m for m in all_mons if not m.hidden]
            return visible if visible else all_mons

    def get_monitor(self, monitor_id: str) -> Optional[MonitorInfo]:
        with self._lock:
            return self._monitors.get(monitor_id)

    def update_monitor_preferences(
        self,
        monitor_id: str,
        *,
        custom_name: Optional[str] = None,
        hidden: Optional[bool] = None,
        calibration: Optional[MonitorCalibration] = None,
        save: bool = True,
    ) -> bool:
        with self._lock:
            mon = self._monitors.get(monitor_id)
            if mon is None:
                return False
            saved = self.config.get_monitor_settings(mon.stable_key)

            if custom_name is not None:
                cleaned = custom_name.strip()
                mon.custom_name = cleaned
                saved.custom_name = cleaned
                mon.display_name = cleaned if cleaned else mon.raw_name

            if hidden is not None:
                mon.hidden = bool(hidden)
                saved.hidden = bool(hidden)

            if calibration is not None:
                mon.calibration = MonitorCalibration(
                    min_output=calibration.min_output,
                    max_output=calibration.max_output,
                    mid_output=calibration.mid_output,
                )
                saved.calibration = MonitorCalibration(
                    min_output=calibration.min_output,
                    max_output=calibration.max_output,
                    mid_output=calibration.mid_output,
                )
                # Re-apply current logical brightness through the new calibration curve
                out_val = mon.calibration.map_input_to_output(mon.brightness)
                self._transition.set_target(
                    mon.monitor_id, out_val, is_hardware=mon.active_backend.is_hardware
                )

        if save:
            self.config_store.save()
        return True

    def update_transition_settings(
        self,
        *,
        enabled: Optional[bool] = None,
        time_constant_sec: Optional[float] = None,
        ddc_interval_ms: Optional[int] = None,
        adaptive_fade_rate: Optional[float] = None,
        save: bool = True,
    ) -> None:
        tr = self.config.transition
        if enabled is not None:
            tr.enabled = bool(enabled)
        if time_constant_sec is not None:
            tr.time_constant_sec = max(0.02, min(0.5, float(time_constant_sec)))
        if ddc_interval_ms is not None:
            tr.ddc_interval_ms = max(15, min(200, int(ddc_interval_ms)))
        if adaptive_fade_rate is not None:
            tr.adaptive_fade_rate = max(0.3, min(15.0, float(adaptive_fade_rate)))
        self._transition.configure(
            enabled=tr.enabled,
            time_constant_sec=tr.time_constant_sec,
            ddc_interval_ms=tr.ddc_interval_ms,
        )
        if save:
            self.config_store.save()

    def switch_backend(self, monitor_id: str, new_kind: BackendKind, *, save: bool = True) -> bool:
        """Switch the active backend seamlessly while preserving current brightness & eye-care warmth."""
        with self._lock:
            mon = self._monitors.get(monitor_id)
            if mon is None or new_kind not in mon.available_backends:
                return False
            if mon.active_backend == new_kind:
                return True

            old_kind = mon.active_backend
            prev_logical = mon.brightness
            eff_ec = 0.0 if self._eye_care_paused else float(mon.eye_care_strength)
            eff_kelvin = eye_care_strength_to_kelvin(eff_ec)

            if old_kind == BackendKind.GAMMA:
                gb = self._backends.get(BackendKind.GAMMA)
                if isinstance(gb, GammaRampBackend):
                    if eff_kelvin < 6500:
                        gb.apply(mon.device_name, brightness=100.0, kelvin=eff_kelvin, force=True)
                    else:
                        gb.reset_monitor(mon.device_name)
            elif old_kind == BackendKind.OVERLAY:
                ob = self._backends.get(BackendKind.OVERLAY)
                if isinstance(ob, OverlayBackend):
                    ob.reset_monitor(mon)

            mon.active_backend = new_kind
            saved = self.config.get_monitor_settings(mon.stable_key)
            saved.preferred_backend = new_kind.value

            # Carry over current logical brightness cleanly into the newly selected backend
            target_out = mon.calibration.map_input_to_output(prev_logical)
            new_backend = self._backends.get(new_kind)
            if new_backend is not None:
                if new_kind == BackendKind.GAMMA and isinstance(new_backend, GammaRampBackend):
                    new_backend.apply(mon.device_name, brightness=target_out, kelvin=eff_kelvin, force=True)
                else:
                    new_backend.set_brightness(mon, target_out)
                mon.brightness = prev_logical
                self._transition.sync_monitor(
                    mon.monitor_id, target_out, new_kind.is_hardware
                )
        if save:
            self.config_store.save()
        _logger.info("Switched monitor %s backend: %s -> %s (kept brightness=%d%%)", mon.display_name, old_kind.value, new_kind.value, prev_logical)
        return True

    def verify_and_heal_gamma(self) -> int:
        """Read-only check across all displays; re-apply Gamma LUT if OS/GPU driver reset it."""
        gb = self._backends.get(BackendKind.GAMMA)
        if not isinstance(gb, GammaRampBackend):
            return 0
        healed = 0
        with self._lock:
            mons = [self._monitors[mid] for mid in self._monitor_order if mid in self._monitors]
            paused = self._eye_care_paused

        for mon in mons:
            if BackendKind.GAMMA not in mon.available_backends:
                continue
            # Never fight an active smooth/imperceptible brightness or eye-care glide
            if self._transition.is_monitor_transitioning(mon.monitor_id):
                continue
            exp_b = (
                mon.calibration.map_input_to_output(mon.brightness)
                if mon.active_backend == BackendKind.GAMMA
                else 100.0
            )
            exp_k = 6500 if paused else eye_care_strength_to_kelvin(mon.eye_care_strength)
            try:
                if gb.verify_and_heal(mon.device_name, exp_b, exp_k):
                    healed += 1
            except Exception as exc:
                _logger.debug("Gamma self-heal check failed for %s: %r", mon.device_name, exc)
        return healed

    def set_brightness(
        self,
        monitor_id: str,
        value: int,
        *,
        async_dispatch: bool = True,
        instant: bool = False,
        source: str = "ui",
        _glide_source: Optional[str] = None,
    ) -> bool:
        """Set logical brightness [0..100] for one monitor with smooth transition."""
        clamped = max(0, min(100, int(round(value))))
        with self._lock:
            mon = self._monitors.get(monitor_id)
            if mon is None:
                return False
            mon.brightness = clamped
            target_out = mon.calibration.map_input_to_output(clamped)
            is_hw = mon.active_backend.is_hardware

        tau_ov, rate_cap = self._adaptive_glide_params(_glide_source or source)
        if async_dispatch and self._transition._worker is not None:
            self._transition.set_target(
                monitor_id,
                target_out,
                is_hardware=is_hw,
                instant=instant,
                tau_override=tau_ov,
                max_rate_per_sec=rate_cap,
            )
            ok = True
        else:
            ok = self._apply_output_now(monitor_id, target_out)
            self._transition.sync_monitor(monitor_id, target_out, is_hw)

        if source != "ui":
            self._notify_listeners({monitor_id: clamped}, source)
        return ok

    def set_all_brightness(
        self,
        value: int,
        *,
        async_dispatch: bool = True,
        instant: bool = False,
        source: str = "ui",
    ) -> Dict[str, int]:
        """Align every visible monitor to the same logical brightness value."""
        clamped = max(0, min(100, int(round(value))))
        updated: Dict[str, int] = {}
        for mon in self.list_monitors(include_hidden=False):
            self.set_brightness(
                mon.monitor_id,
                clamped,
                async_dispatch=async_dispatch,
                instant=instant,
                source="ui",
                _glide_source=source,
            )
            updated[mon.monitor_id] = clamped
        if source != "ui" and updated:
            self._notify_listeners(updated, source)
        return updated

    def apply_linked_delta(
        self,
        delta: int,
        *,
        exclude_monitor_id: Optional[str] = None,
        async_dispatch: bool = True,
        instant: bool = False,
        source: str = "ui",
    ) -> Dict[str, int]:
        """Shift visible monitors by a relative delta, preserving individual offsets."""
        updated: Dict[str, int] = {}
        for mon in self.list_monitors(include_hidden=False):
            if mon.monitor_id == exclude_monitor_id:
                continue
            target = max(0, min(100, mon.brightness + int(delta)))
            self.set_brightness(
                mon.monitor_id,
                target,
                async_dispatch=async_dispatch,
                instant=instant,
                source="ui",
            )
            updated[mon.monitor_id] = target
        if source != "ui" and updated:
            self._notify_listeners(updated, source)
        return updated

    def average_brightness(self) -> int:
        mons = self.list_monitors(include_hidden=False)
        if not mons:
            return 100
        return int(round(sum(m.brightness for m in mons) / len(mons)))

    def _apply_output_now(self, monitor_id: str, output_value: float) -> bool:
        if monitor_id.startswith(_EYE_CARE_STATE_PREFIX):
            real_mid = monitor_id[len(_EYE_CARE_STATE_PREFIX) :]
            with self._lock:
                mon = self._monitors.get(real_mid)
            if mon is None:
                return False
            mon.color_temp_k = eye_care_strength_to_kelvin(output_value)
            # If this monitor uses Gamma for brightness, skip the intermediate Gamma write here —
            # the immediately following brightness write will commit brightness + kelvin atomically.
            if mon.active_backend == BackendKind.GAMMA:
                return True
            return self._apply_monitor_eye_care_now(real_mid, output_value)

        if monitor_id.startswith(_EYE_CARE_PREFIX):
            real_mid = monitor_id[len(_EYE_CARE_PREFIX) :]
            return self._apply_monitor_eye_care_now(real_mid, output_value)

        with self._lock:
            mon = self._monitors.get(monitor_id)
            if mon is None:
                return False
            backend = self._backends.get(mon.active_backend)

        if backend is None:
            return False

        ok = backend.set_brightness(mon, output_value)
        if not ok and mon.active_backend.is_hardware:
            _logger.warning(
                "Hardware backend %s failed at runtime on %s; attempting failover",
                mon.active_backend.value,
                mon.display_name,
            )
            for fallback_kind in (BackendKind.GAMMA, BackendKind.OVERLAY):
                if fallback_kind in mon.available_backends:
                    fb = self._backends.get(fallback_kind)
                    if fb is not None and fb.set_brightness(mon, output_value):
                        with self._lock:
                            mon.active_backend = fallback_kind
                            mon.diagnostic_notes.append(
                                f"运行时硬件写入失败，已自动降级为 {fallback_kind.label}"
                            )
                        return True
        return ok

    def format_diagnostics(self) -> str:
        """Return a human-readable diagnostic report of all detected GPUs and monitors."""
        mons = self.list_monitors(include_hidden=True)
        if not mons:
            return L("未检测到任何活动显示器。", "No active displays detected.")
        lines = [L(f"共检测到 {len(mons)} 台活动显示器：", f"Detected {len(mons)} active display(s):"), ""]
        for i, m in enumerate(mons, 1):
            avail = ", ".join(k.label for k in m.available_backends)
            primary_tag = L(" [主屏]", " [Primary]") if m.is_primary else ""
            hidden_tag = L(" [已隐藏]", " [Hidden]") if m.hidden else ""
            lines.append(f"{i}. {m.display_name}{primary_tag}{hidden_tag}")
            if m.edid_name:
                lines.append(f"   {L('EDID 型号', 'EDID Model')}: {m.edid_name}")
            lines.append(f"   {L('显卡驱动', 'GPU Adapter')}: {m.gpu_name}")
            lines.append(
                f"   {L('系统设备', 'Device')}: {m.device_name} | {L('区域', 'Bounds')}: "
                f"({m.rect.left}, {m.rect.top}, {m.rect.width}x{m.rect.height})"
            )
            lines.append(f"   {L('标识信息', 'Identity')}: UID={m.uid or '-'} | Serial={m.serial or '-'} | Key={m.stable_key}")
            lines.append(
                f"   {L('当前模式', 'Active Mode')}: {m.active_backend.label} | "
                f"{L('逻辑亮度', 'Logical Brightness')}: {m.brightness}% "
                f"({L('校准输出区间', 'Calibrated Range')}: {m.calibration.min_output:.0f}%..{m.calibration.max_output:.0f}%, "
                f"{L('中点', 'Mid')} {m.calibration.mid_output:.0f}%)"
            )
            lines.append(f"   {L('可用模式', 'Available Modes')}: {avail}")
            if m.diagnostic_notes:
                lines.append(f"   {L('诊断备注', 'Notes')}: {'; '.join(m.diagnostic_notes)}")
            lines.append("")
        return "\n".join(lines).rstrip()

    def shutdown(self) -> None:
        """Stop transition engine and safely restore software dimmers (Gamma & Overlay)."""
        self._transition.stop()
        for backend in self._backends.values():
            try:
                backend.restore()
            except Exception as exc:
                _logger.debug("Backend %s restore failed: %r", backend.kind, exc)
