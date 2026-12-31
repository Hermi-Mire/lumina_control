"""Custom vector-rendered logo & multi-size application icon for Lumina Control."""

from __future__ import annotations

import math
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QIcon,
    QLinearGradient,
    QPainter,
    QPen,
    QPixmap,
    QRadialGradient,
)


def render_logo_pixmap(size: int, *, transparent_bg: bool = False) -> QPixmap:
    """Render the Lumina Control emblem at any pixel size with antialiasing."""
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)

    p = QPainter(pixmap)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

    s = float(size)
    cx = cy = s / 2.0

    if not transparent_bg:
        # Rounded midnight-indigo gradient tile
        margin = s * 0.05
        tile_rect = QRectF(margin, margin, s - 2 * margin, s - 2 * margin)
        radius = s * 0.24
        bg = QLinearGradient(0, 0, s, s)
        bg.setColorAt(0.0, QColor("#18223d"))
        bg.setColorAt(0.55, QColor("#253a6e"))
        bg.setColorAt(1.0, QColor("#3a59a8"))
        p.setBrush(bg)
        p.setPen(QPen(QColor(255, 255, 255, 42), max(1.0, s * 0.02)))
        p.drawRoundedRect(tile_rect, radius, radius)

        # Subtle outer halo ring representing balanced dual-display ambient glow
        halo_r = s * 0.35
        halo_pen = QPen(QColor(124, 196, 255, 110), max(1.2, s * 0.038), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        p.setPen(halo_pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawArc(
            QRectF(cx - halo_r, cy - halo_r, halo_r * 2, halo_r * 2),
            40 * 16,
            280 * 16,
        )

    # Warm golden rays
    ray_inner = s * (0.25 if not transparent_bg else 0.30)
    ray_outer = s * (0.37 if not transparent_bg else 0.45)
    ray_width = max(1.6, s * (0.055 if not transparent_bg else 0.075))
    ray_pen = QPen(QColor("#ffd166"), ray_width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
    p.setPen(ray_pen)
    for deg in range(0, 360, 45):
        rad = math.radians(deg)
        p1 = QPointF(cx + math.cos(rad) * ray_inner, cy + math.sin(rad) * ray_inner)
        p2 = QPointF(cx + math.cos(rad) * ray_outer, cy + math.sin(rad) * ray_outer)
        p.drawLine(p1, p2)

    # Glowing sun core with half-tone adaptive-light crescent accent
    core_r = s * (0.19 if not transparent_bg else 0.22)
    core_grad = QRadialGradient(cx - core_r * 0.25, cy - core_r * 0.25, core_r * 1.4)
    core_grad.setColorAt(0.0, QColor("#fff3b0"))
    core_grad.setColorAt(0.55, QColor("#ffca3a"))
    core_grad.setColorAt(1.0, QColor("#f77f00"))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(core_grad)
    p.drawEllipse(QPointF(cx, cy), core_r, core_r)

    p.end()
    return pixmap


def create_app_icon() -> QIcon:
    """Multi-resolution icon for window titles, taskbar, and dialogs."""
    icon = QIcon()
    for sz in (16, 24, 32, 48, 64, 128, 256):
        icon.addPixmap(render_logo_pixmap(sz, transparent_bg=False))
    return icon


def create_tray_icon() -> QIcon:
    """High-contrast crisp icon tuned for small Windows system-tray slots."""
    icon = QIcon()
    for sz in (16, 24, 32, 48, 64):
        icon.addPixmap(render_logo_pixmap(sz, transparent_bg=False))
    return icon


def export_windows_ico(output_path: Path) -> Path:
    """Export a valid multi-resolution Windows .ico file (PNG-encoded frames)."""
    import struct
    from PySide6.QtCore import QBuffer, QIODevice

    sizes = (16, 24, 32, 48, 64, 128, 256)
    png_frames: list[tuple[int, bytes]] = []
    for sz in sizes:
        pm = render_logo_pixmap(sz, transparent_bg=False)
        buf = QBuffer()
        buf.open(QIODevice.OpenModeFlag.WriteOnly)
        pm.save(buf, "PNG")
        png_frames.append((sz, bytes(buf.data())))

    # ICO header: reserved(2), type=1(2), count(2)
    header = struct.pack("<HHH", 0, 1, len(png_frames))
    dir_entries = bytearray()
    offset = 6 + 16 * len(png_frames)
    for sz, png in png_frames:
        w = 0 if sz >= 256 else sz
        h = 0 if sz >= 256 else sz
        dir_entries.extend(struct.pack("<BBBBHHII", w, h, 0, 0, 1, 32, len(png), offset))
        offset += len(png)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_bytes(header + bytes(dir_entries) + b"".join(p for _, p in png_frames))
    return output_path


def export_macos_icns(output_path: Path) -> Path:
    """Export a macOS .icns bundle using Apple's iconutil (falls back to 512px PNG if unavailable)."""
    import shutil
    import subprocess
    import tempfile

    output_path.parent.mkdir(parents=True, exist_ok=True)
    iconutil = shutil.which("iconutil")
    if iconutil:
        with tempfile.TemporaryDirectory() as td:
            iconset = Path(td) / "LuminaControl.iconset"
            iconset.mkdir()
            specs = [
                (16, "icon_16x16.png"),
                (32, "icon_16x16@2x.png"),
                (32, "icon_32x32.png"),
                (64, "icon_32x32@2x.png"),
                (128, "icon_128x128.png"),
                (256, "icon_128x128@2x.png"),
                (256, "icon_256x256.png"),
                (512, "icon_256x256@2x.png"),
                (512, "icon_512x512.png"),
                (1024, "icon_512x512@2x.png"),
            ]
            for sz, fname in specs:
                render_logo_pixmap(sz, transparent_bg=False).save(str(iconset / fname), "PNG")
            subprocess.run(
                [iconutil, "-c", "icns", str(iconset), "-o", str(output_path)],
                check=True,
            )
            return output_path

    # Cross-platform fallback PNG if run outside macOS
    png_path = output_path.with_suffix(".png")
    render_logo_pixmap(512, transparent_bg=False).save(str(png_path), "PNG")
    return png_path
