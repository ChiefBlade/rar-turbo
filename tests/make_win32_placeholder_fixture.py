#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Synthetic old RAR4 Stored multi-volume archive with Win32 v29 headers.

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
data = source.read_bytes()
name = source.name.encode("ascii")
chunk = 64000
parts = [data[i:i+chunk] for i in range(0, len(data), chunk)]
assert 3 <= len(parts) <= 100 and len(data) < 1200000000
for i, payload in enumerate(parts):
    more = i < len(parts)-1
    # Match the observed LARGE/window/split flags, including old numbering,
    # Win32 attributes and version 29. No end-of-archive block.
    flags = 0x8160 | bool(i) | (2 if more else 0)
    unpacked = 1200000000 if i and more else len(data)
    crc = zlib.crc32(payload if more else data)
    body = struct.pack("<IIBIIBBHI", len(payload), unpacked, 2, crc,
                       0x58210000, 29, 0x30, len(name), 0x20)
    body += struct.pack("<II", 0, 0) + name
    raw = b"Rar!\x1a\x07\x00"
    raw += header(0x73, 0x0101, b"\0"*6)
    raw += header(0x74, flags, body) + payload
    path = target if not i else target.with_suffix(f".r{i-1:02d}")
    with path.open("xb") as f:
        f.write(raw)
