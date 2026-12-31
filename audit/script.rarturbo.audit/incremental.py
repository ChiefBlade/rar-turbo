# SPDX-License-Identifier: GPL-2.0-or-later
"""Advisory endpoint checks for RTI1, RTI2 and RTI3. Native Open still validates every volume."""
import os
import struct
import record2
from cacheprobe import archive_path, cache_name, record_digest, MAX_BYTES


def endpoints(data, archive, all_volumes=False):
    if data[:4] in (b"RTI2", b"RTI3"):
        volumes = record2.decode(data, archive)
        # Multi-member cached listings depend on every observed volume.
        return volumes
    if not record_digest(data, archive):
        return None
    end = len(data) - 8
    pos = 4
    def number():
        nonlocal pos
        if pos + 8 > end:
            raise ValueError()
        n = struct.unpack_from("<Q", data, pos)[0]
        pos += 8
        if n > 2**63 - 1:
            raise ValueError()
        return n
    def name(volume=True):
        nonlocal pos
        n = number()
        if not 0 < n <= 8192 or pos+n > end:
            raise ValueError()
        s = data[pos:pos+n].decode("utf-8")
        pos += n
        if s in (".", "..") or any(c in s for c in "/\\:\x00?#"):
            raise ValueError()
        if not record2.safe_name(s, ascii_only=volume):
            raise ValueError()
        return s
    try:
        if name() != archive:
            return None
        name(False)  # member; UTF-8 is permitted
        total, count = number(), number()
        if not total or not 2 <= count <= 4096:
            return None
        result = []
        actual_total = 0
        seen = set()
        for i in range(count):
            volume = name()
            physical, length, size, modified = (number() for _ in range(4))
            if (i == 0 and volume != archive or volume in seen or
                    not length or not modified or physical + length > size):
                return None
            seen.add(volume)
            actual_total += length
            if all_volumes or i in (0, count - 1):
                result.append((volume, size, modified))
        if pos != end or actual_total != total:
            return None
        return result
    except (ValueError, UnicodeError, struct.error):
        return None


def endpoint_match(probe, root, stat, ready):
    """True only if both endpoint metadata match. False if changed; None if unknown."""
    if not probe.path:
        return None
    try:
        filename, archive = cache_name(root)
        with open(os.path.join(probe.path, filename), "rb") as f:
            data = f.read(MAX_BYTES + 1)
        values = endpoints(data, archive)
        if not values:
            return None
        source = archive_path(root)
        parent = source[:-len(archive)]
        for volume, size, modified in values:
            if not ready():
                return None
            current = stat(parent + volume)
            actual = (int(current.st_size()), int(current.st_mtime()))
            if actual != (size, modified):
                return False
        return True
    except Exception:
        return None


def status(roots, probe, retry, ready):
    counts = dict(total=len(roots), indexed=0, deferred=0, pending=0, unknown=0)
    for i, root in enumerate(roots):
        if not ready():
            counts["unknown"] += len(roots) - i
            break
        state = probe.snapshot(root)[0]
        if state == "valid":
            counts["indexed"] += 1
        elif retry.deferred(root):
            counts["deferred"] += 1
        elif state in ("missing", "invalid"):
            counts["pending"] += 1
        else:
            counts["unknown"] += 1
    return counts
