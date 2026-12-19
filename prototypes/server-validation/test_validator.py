# SPDX-License-Identifier: GPL-2.0-or-later
import hashlib
import os
from pathlib import Path
import struct
import tempfile
import unittest
import zlib
from validator import Validator, filename, key_parts, parse


def payload(volumes):
    def n(v): return struct.pack('<Q', v)
    def s(v): return n(len(v)) + v.encode('ascii')
    data = b'RTI1' + s('movie.rar') + s('movie.mkv') + n(3*len(volumes)) + n(len(volumes))
    for v in volumes:
        data += s(v) + n(0) + n(3) + n(3) + n(1700000000)
    return data + n(zlib.crc32(data))


class TestValidator(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.share = self.root / 'media'
        self.folder = self.root / 'index'
        self.parent = self.share / 'movie'
        self.parent.mkdir(parents=True)
        self.folder.mkdir()
        self.names = ['movie.rar'] + [f'movie.r{i:02}' for i in range(70)]
        for name in self.names:
            p = self.parent / name
            p.write_bytes(b'abc')
            os.utime(p, ns=(1700000000000000000,)*2)
        self.key = b'Films/movie/movie.rar'
        self.payload = payload(self.names)
        self.digest = hashlib.sha256(self.payload).digest()
        self.record = self.folder / filename(self.key)
        self.record.write_bytes(b'RTS1\n' + self.key + b'\n' + self.payload)
        self.validator = Validator(self.folder, {'Films': self.share})

    def test_match(self):
        self.assertEqual(self.validator.validate(self.key, self.digest), 'match')
    def test_middle_changed(self):
        p = self.parent / self.names[35]
        p.write_bytes(b'abcd')
        os.utime(p, ns=(1700000000000000000,)*2)
        self.assertEqual(self.validator.validate(self.key, self.digest), 'mismatch')
    def test_middle_timestamp(self):
        os.utime(self.parent / self.names[35], ns=(1700000001000000000,)*2)
        self.assertEqual(self.validator.validate(self.key, self.digest), 'mismatch')
    def test_middle_missing(self):
        (self.parent / self.names[35]).unlink()
        self.assertEqual(self.validator.validate(self.key, self.digest), 'mismatch')
    def test_digest_mismatch(self):
        self.assertEqual(self.validator.validate(self.key, bytes(32)), 'unavailable')
    def test_corrupted_payload(self):
        changed = self.payload[:-1] + bytes([self.payload[-1] ^ 1])
        self.record.write_bytes(b'RTS1\n' + self.key + b'\n' + changed)
        self.assertEqual(self.validator.validate(self.key, hashlib.sha256(changed).digest()), 'unavailable')
    def test_wrong_identity(self):
        self.record.write_bytes(b'RTS1\nFilms/old/movie.rar\n' + self.payload)
        self.assertEqual(self.validator.validate(self.key, self.digest), 'unavailable')
    def test_reject_paths(self):
        for k in [b'Films/../movie.rar', b'Films/CON/movie.rar', b'Films/a./movie.rar', b'Films/a:b/movie.rar', b'Films//movie.rar', b'Films/a%2f/movie.rar', b'Films/COM1.foo/movie.rar', b'Films/\\foo/movie.rar']:
            with self.subTest(k=k):
                self.assertEqual(self.validator.validate(k, self.digest), 'unavailable')
    def test_unmapped_share(self):
        self.assertEqual(self.validator.validate(b'Other/movie/movie.rar', self.digest), 'unavailable')
    def test_duplicate_case(self):
        with self.assertRaises(ValueError):
            parse(payload(['movie.rar', 'movie.r00', 'MOVIE.R00']), 'movie.rar')
    def test_symlink(self):
        p = self.parent / self.names[35]
        p.unlink()
        try:
            p.symlink_to(self.parent / self.names[36])
        except OSError:
            self.skipTest('symlinks unavailable')
        self.assertEqual(self.validator.validate(self.key, self.digest), 'unavailable')


if __name__ == '__main__':
    unittest.main()
