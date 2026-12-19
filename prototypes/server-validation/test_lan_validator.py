# SPDX-License-Identifier: GPL-2.0-or-later
import hmac
import struct
import unittest
import test_validator
from lan_validator import respond, valid_root, secret_from_hex
from validator import filename
import os

class TestLan(unittest.TestCase):
    def setUp(self):
        test_validator.TestValidator.setUp(self)
        self.token = bytes(range(32))
        self.media = valid_root('smb://192.168.1.3/')
        self.nonce = bytes(range(16))
    def request(self, key=None, record=None, root=None):
        key = self.key if key is None else key
        record = self.payload if record is None else record
        root = self.media if root is None else root
        number = int(filename(key)[5:-4])
        mac = lambda data: hmac.digest(self.token, data, 'sha256')
        msg = b'RV1Q'+self.nonce+struct.pack('!Q', number)+mac(b'K'+root+b'\n'+key)+mac(b'I'+record)
        return msg+mac(msg)
    def reply(self, request=None):
        return respond(self.request() if request is None else request, self.validator, self.token, self.media)
    def test_wire_match(self):
        q = self.request()
        r = self.reply(q)
        self.assertEqual(len(q), 124)
        self.assertEqual(len(r), 85)
        self.assertEqual(r[:4], b'RV1R')
        self.assertEqual(r[4:20], self.nonce)
        self.assertEqual(r[20:52], q[92:])
        self.assertEqual(r[52:53], b'M')
        self.assertEqual(r[53:], hmac.digest(self.token, r[:53], 'sha256'))
        self.assertNotIn(self.key, q)
        self.assertNotIn(self.token, q)
        self.assertNotIn(self.payload, q)
    def test_wire_changed_middle(self):
        (self.parent / self.names[35]).write_bytes(b'changed')
        self.assertEqual(self.reply()[52:53], b'X')
    def test_wire_wrong_root(self):
        self.assertEqual(self.reply(self.request(root=b'smb://different/'))[52:53], b'U')
    def test_wire_wrong_payload(self):
        self.assertEqual(self.reply(self.request(record=b'not the record'))[52:53], b'U')
    def test_wire_bad_auth(self):
        q=self.request()
        self.assertIsNone(self.reply(q[:-1]+bytes([q[-1]^1])))
    def test_wire_bad_length(self):
        self.assertIsNone(self.reply(self.request()+b'x'))
    def test_wire_unpublished(self):
        self.record.unlink()
        self.assertEqual(self.reply()[52:53], b'U')
    def test_token(self):
        self.assertEqual(secret_from_hex(self.token.hex()),self.token)
        for bad in ('abc', 'g'*64, None):
            with self.assertRaises(ValueError): secret_from_hex(bad)

if __name__ == '__main__': unittest.main()
