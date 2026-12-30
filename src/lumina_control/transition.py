"""Non-linear exponential ease-out brightness transition engine.

Provides responsive tracking when the user drags a slider or scrolls quickly,
while smoothly decelerating into the target brightness so transitions feel
fluid rather than jerky or stepped.
"""

from __future__ import annotations

import math
import threading
import time
from dataclasses import dataclass
from typing import Callable, Dict, Optional

ApplyCallback = Callable[[str, float], bool]


def step_exponential_ease(
    current: float,
    target: float,
    dt: float,
    tau: float,
    *,
    max_rate_per_sec: Optional[float] = None,
    epsilon: float = 0.12,
) -> float:
    """Advance `current` toward `target` using C1-continuous exponential ease-out.

    - Large delta => fast initial catch-up when `max_rate_per_sec` is None (interactive drag).
    - When `max_rate_per_sec` is set (adaptive auto mode), caps slew rate so luminance/color
      glides below human noticeable step thresholds (imperceptible transition).
    - Small delta => smooth deceleration into `target` (zero abrupt steps).
    """
    diff = target - current
    if abs(diff) <= epsilon or tau <= 1e-4 or dt <= 0.0:
        return target
    alpha = 1.0 - math.exp(-dt / tau)
    step = diff * alpha
    if max_rate_per_sec is not None and max_rate_per_sec > 0.0:
        max_step = max_rate_per_sec * dt
        if abs(step) > max_step:
            step = math.copysign(max_step, step)
    nxt = current + step
    if abs(target - nxt) <= epsilon:
        return target
    return nxt


@dataclass
class _TrackState:
    current: float
    target: float
    is_hardware: bool
    last_sent: Optional[float] = None
    last_write_ts: float = 0.0
    settled: bool = True
    tau_override: Optional[float] = None
    max_rate_per_sec: Optional[float] = None
    epsilon: float = 0.12


class SmoothTransitionEngine:
    """Background 60Hz interpolator that sleeps at 0% CPU when all displays are settled."""

    FRAME_INTERVAL = 1.0 / 60.0  # ~16.7ms loop tick
    # Cap software Gamma/Overlay writes to 20Hz (50ms) — visually fluid while dramatically
    # reducing GDI SetDeviceGammaRamp ioctl pressure on legacy dual-GPU WDDM drivers.
    SW_MIN_INTERVAL = 0.050

    def __init__(
        self,
        apply_fn: ApplyCallback,
        *,
        enabled: bool = True,
        time_constant_sec: float = 0.12,
        ddc_interval_ms: int = 38,
        start_worker: bool = True,
    ) -> None:
        self._apply_fn = apply_fn
        self.enabled = enabled
        self.time_constant_sec = max(0.02, float(time_constant_sec))
        self.ddc_interval_sec = max(0.015, float(ddc_interval_ms) / 1000.0)

        self._tracks: Dict[str, _TrackState] = {}
        self._cond = threading.Condition()
        self._stop_event = threading.Event()
        self._worker: Optional[threading.Thread] = None

        if start_worker:
            self._worker = threading.Thread(
                target=self._loop, name="LuminaSmoothEngine", daemon=True
            )
            self._worker.start()

    def configure(
        self,
        *,
        enabled: Optional[bool] = None,
        time_constant_sec: Optional[float] = None,
        ddc_interval_ms: Optional[int] = None,
    ) -> None:
        with self._cond:
            if enabled is not None:
                self.enabled = bool(enabled)
            if time_constant_sec is not None:
                self.time_constant_sec = max(0.02, min(0.5, float(time_constant_sec)))
            if ddc_interval_ms is not None:
                self.ddc_interval_sec = max(0.015, min(0.25, float(ddc_interval_ms) / 1000.0))

    def sync_monitor(self, monitor_id: str, current_output: float, is_hardware: bool) -> None:
        """Seed or resync a monitor's current output level without triggering a write."""
        val = max(0.0, min(100.0, float(current_output)))
        with self._cond:
            self._tracks[monitor_id] = _TrackState(
                current=val,
                target=val,
                is_hardware=is_hardware,
                last_sent=val,
                settled=True,
            )

    def remove_missing(self, active_ids: set[str]) -> None:
        with self._cond:
            for mid in list(self._tracks.keys()):
                if mid not in active_ids:
                    self._tracks.pop(mid, None)

    def set_target(
        self,
        monitor_id: str,
        target_output: float,
        *,
        is_hardware: bool,
        instant: bool = False,
        tau_override: Optional[float] = None,
        max_rate_per_sec: Optional[float] = None,
        epsilon: Optional[float] = None,
    ) -> None:
        target = max(0.0, min(100.0, float(target_output)))
        eps = float(epsilon) if epsilon is not None else (0.04 if max_rate_per_sec else 0.12)
        with self._cond:
            track = self._tracks.get(monitor_id)
            if track is None:
                track = _TrackState(
                    current=target,
                    target=target,
                    is_hardware=is_hardware,
                    settled=True,
                )
                self._tracks[monitor_id] = track
            track.is_hardware = is_hardware
            track.tau_override = tau_override
            track.max_rate_per_sec = max_rate_per_sec
            track.epsilon = eps

            # Avoid waking worker unnecessarily when already settled at the exact target
            if (
                not instant
                and track.settled
                and track.last_sent is not None
                and abs(track.current - target) <= eps
            ):
                track.target = target
                return

            track.target = target
            if instant or not self.enabled or self._worker is None:
                track.current = target
                track.settled = False
            else:
                track.settled = False
            self._cond.notify()

    def stop(self) -> None:
        self._stop_event.set()
        with self._cond:
            self._tracks.clear()
            self._cond.notify_all()
        if self._worker is not None and self._worker.is_alive():
            self._worker.join(timeout=1.0)

    def _has_active_tracks(self) -> bool:
        return any(not t.settled for t in self._tracks.values())

    def is_monitor_transitioning(self, monitor_id: str) -> bool:
        """Return True if either brightness or eye-care track for this monitor is actively gliding."""
        ec_id = f"__eye_care__:{monitor_id}"
        with self._cond:
            t_b = self._tracks.get(monitor_id)
            t_e = self._tracks.get(ec_id)
            return bool(
                (t_b is not None and not t_b.settled)
                or (t_e is not None and not t_e.settled)
            )

    def _loop(self) -> None:
        prev_tick = time.monotonic()
        while not self._stop_event.is_set():
            with self._cond:
                while not self._has_active_tracks() and not self._stop_event.is_set():
                    self._cond.wait(timeout=0.25)
                    prev_tick = time.monotonic()
                if self._stop_event.is_set():
                    break

                now = time.monotonic()
                dt = max(0.001, min(0.1, now - prev_tick))
                prev_tick = now

                writes: list[tuple[str, float]] = []
                for mid, track in list(self._tracks.items()):
                    if track.settled:
                        continue

                    if self.enabled:
                        eff_tau = (
                            track.tau_override
                            if track.tau_override is not None
                            else self.time_constant_sec
                        )
                        nxt = step_exponential_ease(
                            track.current,
                            track.target,
                            dt,
                            eff_tau,
                            max_rate_per_sec=track.max_rate_per_sec,
                            epsilon=track.epsilon,
                        )
                    else:
                        nxt = track.target

                    track.current = nxt
                    reached = abs(track.target - nxt) <= track.epsilon

                    if track.is_hardware:
                        target_int = int(round(track.target))
                        nxt_int = target_int if reached else int(round(nxt))
                        last_int = (
                            None if track.last_sent is None else int(round(track.last_sent))
                        )
                        elapsed = now - track.last_write_ts
                        should_write = False
                        if reached:
                            should_write = (last_int != target_int) or (track.last_sent is None)
                            if should_write and elapsed < self.ddc_interval_sec:
                                # Wait until hardware bus interval clears before final settle
                                continue
                            track.settled = True
                        elif nxt_int != last_int and elapsed >= self.ddc_interval_sec:
                            should_write = True

                        if should_write:
                            track.last_sent = float(nxt_int)
                            track.last_write_ts = now
                            writes.append((mid, float(nxt_int)))
                    else:
                        # Software Gamma / Overlay supports fine floating-point precision (~33Hz capped)
                        elapsed = now - track.last_write_ts
                        sw_delta_min = 0.035 if track.max_rate_per_sec else 0.08
                        should_write = (
                            track.last_sent is None
                            or (abs(nxt - track.last_sent) >= sw_delta_min and elapsed >= self.SW_MIN_INTERVAL)
                            or reached
                        )
                        if reached:
                            if not should_write and elapsed < self.SW_MIN_INTERVAL:
                                continue
                            nxt = track.target
                            track.current = nxt
                            track.settled = True
                        if should_write:
                            track.last_sent = nxt
                            track.last_write_ts = now
                            writes.append((mid, nxt))

            # Execute actual backend calls outside the lock so UI/hotkeys never stall.
            # Coalesce simultaneous brightness + eye-care writes for the same monitor into ONE write!
            if writes:
                coalesced: list[tuple[str, float]] = []
                ec_map: dict[str, float] = {}
                for mid, out_val in writes:
                    if mid.startswith("__eye_care__:"):
                        ec_map[mid[len("__eye_care__:") :]] = out_val
                    else:
                        coalesced.append((mid, out_val))
                # Apply eye-care first so any combined brightness+eyecare Gamma monitor gets updated cleanly
                # and skip redundant duplicate Gamma write when both fired in the same tick.
                emitted_ec: set[str] = set()
                for mid, out_val in coalesced:
                    if mid in ec_map:
                        # Update eye-care kelvin state first, then brightness+kelvin writes once
                        self._apply_fn(f"__eye_care_state__:{mid}", ec_map[mid])
                        emitted_ec.add(mid)
                    self._apply_fn(mid, out_val)
                for real_mid, ec_val in ec_map.items():
                    if real_mid not in emitted_ec:
                        self._apply_fn(f"__eye_care__:{real_mid}", ec_val)

            # Sleep remainder of the 60Hz frame
            frame_elapsed = time.monotonic() - prev_tick
            remaining = self.FRAME_INTERVAL - frame_elapsed
            if remaining > 0.001 and not self._stop_event.is_set():
                with self._cond:
                    self._cond.wait(timeout=remaining)
