# SPDX-License-Identifier: GPL-2.0-or-later
"""One trusted local publisher. Clients have read-only access to the folder."""
import os
import tempfile
from urllib.parse import unquote
from cacheprobe import cache_name, MAX_BYTES
from incremental import endpoints


def mapped_root(value):
    path = value.replace("\\", "/")
    if not path or len(path.encode()) > 32767:
        raise ValueError()
    if not path.endswith("/"):
        path += "/"
    validate(path)
    return path


def validate(path):
    if path.startswith("smb://"):
        rest = path[6:]
    elif path.startswith("/"):
        rest = path[1:]
    elif path[1:3] == ":/":
        rest = path[3:]
    else:
        raise ValueError()
    if (not rest or rest.startswith("/") or "//" in rest or "/../" in path or
            "/./" in path or any(c in "@%?#|:" or ord(c) < 32 for c in rest)):
        raise ValueError()


def identity(source, media):
    path = source.replace("\\", "/")
    if path.startswith("smb://"):
        host, sep, suffix = path[6:].partition("/")
        path = "smb://" + host.rsplit("@", 1)[-1] + sep + suffix
    validate(path)
    if not path.startswith(media) or len(path.encode()) > 32768:
        raise ValueError()
    key = path[len(media):].encode()
    if not 0 < len(key) <= 8192:
        raise ValueError()
    return key


def filename(key):
    h = 14695981039346656037
    for byte in key:
        h = ((h ^ byte) * 1099511628211) & 0xFFFFFFFFFFFFFFFF
    return f"rts1-{h}.rts"


class Publisher:
    def __init__(self, probe, media, folder, stat, active):
        self.media = mapped_root(media)
        if (not probe.path or not os.path.isabs(folder) or
                folder.startswith(("//", "\\\\")) or not os.path.isdir(folder)):
            raise ValueError()
        self.local, self.folder = probe.path, folder
        self.stat, self.active = stat, active
        self.counts = dict(published=0, identical=0, not_published=0)

    def __call__(self, root):
        try:
            result = self.publish(root)
        except Exception:
            # Never log authenticated URLs or OS exceptions.
            result = "not_published"
        self.counts[result] += 1

    def publish(self, root):
        source = unquote(root[6:].partition("/")[0], errors="strict")
        key = identity(source, self.media)
        name, archive = cache_name(root)
        target = os.path.join(self.folder, filename(key))
        prefix = b"RTS1\n" + key + b"\n"
        if not self.active():
            return "not_published"
        # Acquire before reading the current local record. Never steal a lock.
        lock = target + ".lock"
        os.mkdir(lock)
        try:
            with open(os.path.join(self.local, name), "rb") as f:
                data = f.read(MAX_BYTES + 1)
            volumes = endpoints(data, archive, all_volumes=True)
            if not volumes:
                return "not_published"
            try:
                with open(target, "rb") as f:
                    previous = f.read(MAX_BYTES + len(prefix) + 1)
                if not previous.startswith(prefix):
                    return "not_published"
                if previous == prefix + data:
                    return "identical"
            except FileNotFoundError:
                pass
            # A stale local snapshot must never displace a newer live generation.
            parent = source[:-len(archive)]
            for volume, size, modified in volumes:
                if not self.active():
                    return "not_published"
                info = self.stat(parent + volume)
                if (int(info.st_size()), int(info.st_mtime())) != (size, modified):
                    return "not_published"
            tmp = tempfile.NamedTemporaryFile(dir=self.folder, prefix=".rts-", delete=False)
            try:
                with tmp:
                    tmp.write(prefix + data)
                    tmp.flush()
                    os.fsync(tmp.fileno())
                if not self.active():
                    return "not_published"
                os.replace(tmp.name, target)
            finally:
                try:
                    os.unlink(tmp.name)
                except FileNotFoundError:
                    pass
            return "published"
        finally:
            os.rmdir(lock)
