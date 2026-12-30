"""EDID monitor name extraction utilities."""

from __future__ import annotations

from typing import Optional


def parse_edid_monitor_name(edid_hex: Optional[str]) -> Optional[str]:
    """Extract the 0xFC ASCII monitor name descriptor from a raw EDID hex string.

    For example, turns generic Windows names like 'AOC Generic Monitor' into 'Q2490W1'.
    """
    if not edid_hex:
        return None
    cleaned = "".join(edid_hex.split())
    try:
        raw = bytes.fromhex(cleaned)
    except ValueError:
        return None

    if len(raw) < 126:
        return None

    # Standard EDID 1.x has four 18-byte descriptor blocks at offsets 54, 72, 90, 108
    for offset in (54, 72, 90, 108):
        block = raw[offset : offset + 18]
        if len(block) < 18:
            continue
        # Monitor Name descriptor header: 0x00 0x00 0x00 0xFC 0x00
        if block[0] == 0x00 and block[1] == 0x00 and block[2] == 0x00 and block[3] == 0xFC:
            text_bytes = block[5:18]
            # Terminated by 0x0A (LF) and padded with 0x20 (space) or 0x00
            if 0x0A in text_bytes:
                text_bytes = text_bytes[: text_bytes.index(0x0A)]
            name = text_bytes.decode("ascii", errors="ignore").strip("\x00 ").strip()
            if name:
                return name
    return None
