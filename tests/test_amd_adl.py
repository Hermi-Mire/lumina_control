"""Tests for AMD ADL DDCBlockAccess MCCS VCP packet encoding and decoding."""

from __future__ import annotations

from lumina_control.backends.amd_adl import (
    build_vcp_get_packet,
    build_vcp_set_packet,
    parse_vcp_reply_packet,
)


def test_build_vcp_get_packet_checksum() -> None:
    pkt = build_vcp_get_packet(0x10)
    assert len(pkt) == 6
    assert pkt[:5] == bytes([0x6E, 0x51, 0x82, 0x01, 0x10])
    # XOR of all 6 bytes (including leading 0x6E and trailing checksum) must be 0
    xor_val = 0
    for b in pkt:
        xor_val ^= b
    assert xor_val == 0


def test_build_vcp_set_packet_checksum() -> None:
    pkt = build_vcp_set_packet(75, vcp_code=0x10)
    assert len(pkt) == 8
    assert pkt[:5] == bytes([0x6E, 0x51, 0x84, 0x03, 0x10])
    assert pkt[5] == 0
    assert pkt[6] == 75
    xor_val = 0
    for b in pkt:
        xor_val ^= b
    assert xor_val == 0


def test_parse_vcp_reply_valid_and_corrupted() -> None:
    # Construct valid reply: cur=70 (0x0046), max=100 (0x0064)
    header_and_body = bytes([0x6E, 0x88, 0x02, 0x00, 0x10, 0x00, 0x00, 0x64, 0x00, 0x46])
    chk = 0x50
    for b in header_and_body:
        chk ^= b
    full_reply = header_and_body + bytes([chk])

    assert parse_vcp_reply_packet(full_reply) == (70, 100)
    # Also accept driver-stripped reply without leading 0x6E
    assert parse_vcp_reply_packet(full_reply[1:]) == (70, 100)
    # Corrupted checksum must be rejected
    bad_reply = header_and_body + bytes([chk ^ 0xFF])
    assert parse_vcp_reply_packet(bad_reply) is None
