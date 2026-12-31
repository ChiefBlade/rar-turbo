# SPDX-License-Identifier: GPL-2.0-or-later
"""Read-only observation of RTI1, RTI2 and RTI3 local caches.

This is not source validation or proof that the VFS served a cache hit.
A key mismatch must remain unconfirmed, never be treated as a hit.
"""
import hashlib
import os
import struct
import zlib
import record2
from urllib.parse import unquote

MAX_BYTES = 4 * 1024 * 1024
COUNTERS = ("created", "updated", "existing", "no_matching_record", "unconfirmed")


def archive_path(root):
    archive = unquote(root[6:].partition("/")[0])
    # Kodi's RAR VFS passes absolute Windows drive paths to RAR Turbo
    # with forward slashes even if the library URL encoded backslashes.
    # Do NOT normalize SMB, NFS, Unix names, UNC paths, case or dot segments.
    if (len(archive) >= 3 and archive[0] in "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
            and archive[1] == ":" and archive[2] in "/\\"):
        archive = archive.replace("\\", "/")
    return archive


def cache_name(root):
    archive = archive_path(root)
    h = 14695981039346656037
    for byte in archive.encode("utf-8"):
        h = ((h ^ byte) * 1099511628211) & 0xFFFFFFFFFFFFFFFF
    return str(h) + ".rti", archive.rsplit("/", 1)[-1]


def record_digest(data, archive):
    if data[:4] in (b"RTI2", b"RTI3"):
        return hashlib.sha256(data).digest() if record2.decode(data, archive) else None
    # RTI1 stores the archive's basename and a CRC32 in a uint64 tail.
    # This checks identity and integrity of the observed file, not live volumes.
    if not 20 <= len(data) <= MAX_BYTES or data[:4] != b"RTI1":
        return None
    size = struct.unpack_from("<Q", data, 4)[0]
    if not 1 <= size <= 8192 or 12 + size > len(data) - 8:
        return None
    if data[12:12 + size] != archive.encode("utf-8"):
        return None
    if struct.unpack_from("<Q", data, len(data) - 8)[0] != zlib.crc32(data[:-8]):
        return None
    return hashlib.sha256(data).digest()


class CacheProbe:
    def __init__(self, path):
        self.path = path if path and os.path.isabs(path) else None

    def snapshot(self, root):
        if not self.path:
            return ("unknown", None)
        try:
            name, archive = cache_name(root)
            with open(os.path.join(self.path, name), "rb") as file:
                data = file.read(MAX_BYTES + 1)
            digest = record_digest(data, archive)
            return ("valid", digest) if digest else ("invalid", None)
        except FileNotFoundError:
            return ("missing", None)
        except Exception:
            return ("unknown", None)


def classify(before, after):
    if before[0] == "unknown" or after[0] == "unknown":
        return "unconfirmed"
    if after[0] == "missing":
        return "no_matching_record"
    if after[0] != "valid":
        return "unconfirmed"
    if before[0] == "missing":
        return "created"
    if before[0] == "invalid" or before[1] != after[1]:
        return "updated"
    return "existing"
