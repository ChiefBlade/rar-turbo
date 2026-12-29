#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Synthetic old RAR4 Stored multi-volume archives with legacy size placeholders.

Models the observed layout, not any user media. All bytes come from the
synthetic source file. Each header's CRC and the split-data CRCs are correct.
"""
import pathlib
import struct
import sys
import zlib


def header(kind, flags, body=b""):
    raw = struct.pack("<BHH", kind, flags, 7 + len(body)) + body
    return struct.pack("<H", zlib.crc32(raw) & 0xFFFF) + raw


source = pathlib.Path(sys.argv[1])
target = pathlib.Path(sys.argv[2])
variant = sys.argv[3] if len(sys.argv) > 3 else "win32-v29"
# host, unpack version, file flag base, attributes, interior placeholder
variants = {
    "win32-v29": (2, 29, 0x8160, 0x20, 1200000000),
    "win32-v20": (2, 20, 0x8160, 0x20, 1080193437),
    "unix-v20": (3, 20, 0x90c0, 0x81a4, 2000000000),
    "win32-small": (2, 29, 0x8160, 0x20, 240000),
    "win32-near": (2, 29, 0x8160, 0x20, 1280000),
    "unix-small": (3, 20, 0x90c0, 0x81a4, 2000000),
    "mac-unknown": (4, 20, 0x80c0, 0x20, 0xffffffff),
    "mac-mixed-reject": (4, 20, 0x80c0, 0x20, 0xffffffff),
    "unix-unknown-reject": (3, 20, 0x90c0, 0x81a4, 0xffffffff),
    "unix-v29-reject": (3, 29, 0x90c0, 0x81a4, 2000000000),
}
host, version, base_flags, attrs, placeholder = variants[variant]
data = source.read_bytes()
name = source.name.encode("ascii")
chunk = 64000
parts = [data[i:i+chunk] for i in range(0, len(data), chunk)]
assert 3 <= len(parts) <= 100 and len(data) != placeholder
if variant in ("win32-small", "win32-near", "unix-small"):
    assert chunk <= placeholder < len(data)
for i, payload in enumerate(parts):
    more = i < len(parts)-1
    # Match the observed file flags, old numbering and host attributes.
    flags = base_flags | bool(i) | (2 if more else 0)
    unpacked = placeholder if i and more else len(data)
    if placeholder == 0xffffffff and i:
        unpacked = len(data) if variant == "mac-mixed-reject" and not more else placeholder
    crc = zlib.crc32(payload if more else data)
    body = struct.pack("<IIBIIBBHI", len(payload), unpacked, host, crc,
                       0x58210000, version, 0x30, len(name), attrs)
    if flags & 0x100:
        body += struct.pack("<II", 0, 0)
    body += name
    raw = b"Rar!\x1a\x07\x00"
    raw += header(0x73, 0x0101 if variant in ("win32-v29", "win32-small", "win32-near") or not i else 0x0001, b"\0"*6)
    raw += header(0x74, flags, body) + payload
    if host == 4:
        # Match the Mac set: repeated total count, data CRC, recovery space.
        raw += header(0x7b, 0x400e, struct.pack("<IH7x", zlib.crc32(raw), len(parts)))
    path = target if not i else target.with_suffix(f".r{i-1:02d}")
    with path.open("xb") as f:
        f.write(raw)
