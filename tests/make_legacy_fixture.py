#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Generate a small RAR4 stored archive with the .rar/.r00 naming scheme."""
import pathlib
import struct
import sys
import zlib

def header(kind, flags, body=b""):
    raw = struct.pack("<BHH", kind, flags, 7 + len(body)) + body
    return struct.pack("<H", zlib.crc32(raw) & 0xffff) + raw

source = pathlib.Path(sys.argv[1])
data = source.read_bytes()
name = source.name.encode("ascii")
target = pathlib.Path(sys.argv[2])
chunk = 64000
parts = [data[i:i+chunk] for i in range(0, len(data), chunk)]
assert 1 < len(parts) < 101
for i, payload in enumerate(parts):
    more = i < len(parts)-1
    flags = 0x8000 | (1 if i else 0) | (2 if more else 0)
    crc = zlib.crc32(payload if more else data)
    body = struct.pack("<IIBIIBBHI", len(payload), len(data), 3, crc,
                       0x58210000, 20, 0x30, len(name), 0o100644) + name
    raw = b"Rar!\x1a\x07\x00"
    raw += header(0x73, 1 | (0x100 if i == 0 else 0), b"\0"*6)
    raw += header(0x74, flags, body) + payload
    raw += header(0x7b, 1 if more else 0)
    path = target if i == 0 else target.with_suffix(f".r{i-1:02d}")
    path.write_bytes(raw)
