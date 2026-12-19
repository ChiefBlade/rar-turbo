# SPDX-License-Identifier: GPL-2.0-or-later
"""Experimental local-only validation engine. No listener or network trust implied.

Only trusted publisher records and explicitly configured local share roots may
be used. A future client must still compare results in shadow mode with Kodi.
"""
import hashlib
import hmac
import os
from pathlib import Path
import re
import stat
import struct
import zlib

MAX_BYTES = 4 * 1024 * 1024
MAX_VOLUMES = 4096
MAX_KEY = 8192
RESERVED = re.compile(r"^(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\.|$)", re.I)


def component(value):
    # Conservative portable subset; unsupported archive names fall back to Kodi.
    if (not value or value in ('.', '..') or value[-1] in ' .' or
            any(ord(c) < 32 or ord(c) >= 127 or c in '/\\:<>"|?*@%' for c in value) or
            RESERVED.match(value)):
        raise ValueError('unsupported path component')
    return value


def key_parts(key):
    if not isinstance(key, bytes) or not 1 <= len(key) <= MAX_KEY:
        raise ValueError('invalid key')
    parts = tuple(component(v) for v in key.decode('ascii').split('/'))
    if len(parts) < 2 or not parts[-1].lower().endswith('.rar'):
        raise ValueError('invalid archive path')
    return parts


def filename(key):
    key_parts(key)
    h = 14695981039346656037
    for b in key:
        h = ((h ^ b) * 1099511628211) & 0xFFFFFFFFFFFFFFFF
    return f'rts1-{h}.rts'


def parse(record, archive):
    if (not 20 <= len(record) <= MAX_BYTES or record[:4] != b'RTI1' or
            struct.unpack_from('<Q', record, len(record) - 8)[0] != zlib.crc32(record[:-8])):
        raise ValueError('invalid record')
    pos, end = 4, len(record)-8
    def number():
        nonlocal pos
        if pos + 8 > end:
            raise ValueError('truncated record')
        n = struct.unpack_from('<Q', record, pos)[0]
        pos += 8
        if n > 2**63 - 1:
            raise ValueError('invalid number')
        return n
    def name():
        nonlocal pos
        n = number()
        if not 1 <= n <= 8192 or pos + n > end:
            raise ValueError('invalid name')
        raw = record[pos:pos+n]
        pos += n
        return component(raw.decode('ascii'))
    if name() != archive:
        raise ValueError('wrong archive')
    name()  # member
    total, count = number(), number()
    if not total or not 2 <= count <= MAX_VOLUMES:
        raise ValueError('invalid extents')
    result, seen, actual = [], set(), 0
    for i in range(count):
        volume = name()
        offset, length, size, modified = (number() for _ in range(4))
        folded = volume.lower()
        if ((i == 0 and volume != archive) or folded in seen or not length or
                not modified or offset + length > size):
            raise ValueError('invalid extent')
        seen.add(folded)
        actual += length
        result.append((volume, size, modified))
    if pos != end or actual != total:
        raise ValueError('invalid extent total')
    return result


def checked(path, directory):
    s = path.lstat()
    if (stat.S_ISLNK(s.st_mode) or
            getattr(s, 'st_file_attributes', 0) & getattr(stat, 'FILE_ATTRIBUTE_REPARSE_POINT', 0x400) or
            not (stat.S_ISDIR(s.st_mode) if directory else stat.S_ISREG(s.st_mode))):
        raise ValueError('unsupported filesystem object')
    return s


def root_path(path):
    p = Path(path)
    if not p.is_absolute() or str(p).startswith(('//', '\\\\')) or '..' in p.parts:
        raise ValueError('only absolute local paths allowed')
    # Refuse symlink/junction ancestors including the configured root itself.
    for ancestor in reversed(p.parents):
        checked(ancestor, True)
    checked(p, True)
    return p


class Validator:
    def __init__(self, shared_folder, shares):
        self.folder = root_path(shared_folder)
        self.shares = {component(k): root_path(v) for k, v in shares.items()}
        if len({k.lower() for k in self.shares}) != len(self.shares):
            raise ValueError('ambiguous share roots')

    def _read(self, name):
        checked(self.folder, True)
        target = self.folder / name
        checked(target, False)
        with target.open('rb') as f:
            data = f.read(MAX_BYTES + MAX_KEY + 7)
        if not data.startswith(b'RTS1\n'):
            raise ValueError('bad header')
        end = data.find(b'\n', 5, MAX_KEY+6)
        if end < 0:
            raise ValueError('bad key')
        key = data[5:end]
        if filename(key) != name:
            raise ValueError('wrong filename')
        payload = data[end+1:]
        if len(payload) > MAX_BYTES:
            raise ValueError('oversize payload')
        return key, payload

    def _check(self, key, payload):
        parts = key_parts(key)
        root = self.shares.get(parts[0])
        if root is None:
            return 'unavailable'
        volumes = parse(payload, parts[-1])
        parent = root_path(root)
        for name in parts[1:-1]:
            parent = parent / name
            checked(parent, True)
        for volume, size, modified in volumes:
            try:
                info = checked(parent / volume, False)
            except FileNotFoundError:
                return 'mismatch'
            if (info.st_size, info.st_mtime_ns // 1_000_000_000) != (size, modified):
                return 'mismatch'
        return 'match'

    def validate(self, key, digest):
        """Check exact published payload, then local metadata."""
        try:
            if not isinstance(digest, bytes) or len(digest) != 32:
                return 'unavailable'
            actual_key, payload = self._read(filename(key))
            if actual_key != key or not hmac.compare_digest(hashlib.sha256(payload).digest(), digest):
                return 'unavailable'
            return self._check(key, payload)
        except (OSError, ValueError, UnicodeError, struct.error, TypeError):
            return 'unavailable'

    def validate_tags(self, number, identity, record, secret, media_root):
        """Validate one read of the publisher record using keyed wire tags."""
        try:
            if not 0 <= number < 2**64:
                return 'unavailable'
            key, payload = self._read(f'rts1-{number}.rts')
            mac = lambda data: hmac.digest(secret, data, 'sha256')
            if not hmac.compare_digest(mac(b'K'+media_root+b'\n'+key), identity):
                return 'unavailable'
            if not hmac.compare_digest(mac(b'I'+payload), record):
                return 'unavailable'
            return self._check(key, payload)
        except (OSError, ValueError, UnicodeError, struct.error, TypeError):
            return 'unavailable'
