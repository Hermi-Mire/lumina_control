"""Spatial multi-monitor navigation helper using Windows virtual desktop Rect coordinates."""

from __future__ import annotations

import math
from typing import Optional, Sequence

from .models import MonitorInfo


def _center(mon: MonitorInfo) -> tuple[float, float]:
    r = mon.rect
    return (r.left + r.width / 2.0, r.top + r.height / 2.0)


def find_spatial_neighbor(
    monitors: Sequence[MonitorInfo],
    current_id: Optional[str],
    direction: str,
) -> Optional[str]:
    """Return the monitor_id best matching a spatial step ('left', 'right', 'up', 'down').

    If `current_id` is None (e.g. 'All monitors' is selected):
    - 'left' picks the leftmost monitor
    - 'right' picks the rightmost monitor
    - 'up' picks the topmost monitor
    - 'down' picks the bottommost monitor
    """
    if not monitors:
        return None
    if len(monitors) == 1:
        return monitors[0].monitor_id

    if current_id is None:
        if direction == "left":
            return min(monitors, key=lambda m: _center(m)[0]).monitor_id
        if direction == "right":
            return max(monitors, key=lambda m: _center(m)[0]).monitor_id
        if direction == "up":
            return min(monitors, key=lambda m: _center(m)[1]).monitor_id
        if direction == "down":
            return max(monitors, key=lambda m: _center(m)[1]).monitor_id
        return monitors[0].monitor_id

    cur = next((m for m in monitors if m.monitor_id == current_id), None)
    if cur is None:
        return monitors[0].monitor_id

    cx, cy = _center(cur)
    best_id: Optional[str] = None
    best_score = float("inf")

    for cand in monitors:
        if cand.monitor_id == cur.monitor_id:
            continue
        nx, ny = _center(cand)
        dx = nx - cx
        dy = ny - cy

        if direction == "left" and dx >= -10:
            continue
        if direction == "right" and dx <= 10:
            continue
        if direction == "up" and dy >= -10:
            continue
        if direction == "down" and dy <= 10:
            continue

        # Weight orthogonal offset more heavily so aligned neighbors win over diagonal ones
        if direction in ("left", "right"):
            primary_dist = abs(dx)
            ortho_dist = abs(dy)
        else:
            primary_dist = abs(dy)
            ortho_dist = abs(dx)

        score = math.hypot(primary_dist, ortho_dist * 1.8)
        if score < best_score:
            best_score = score
            best_id = cand.monitor_id

    return best_id
