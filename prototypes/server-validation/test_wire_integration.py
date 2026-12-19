# SPDX-License-Identifier: GPL-2.0-or-later
"""Run the actual C++ transport against the Python validator on loopback."""
import os
import socket
import subprocess
import threading
import unittest
from lan_validator import respond
import test_validator

class TestWire(unittest.TestCase):
    def setUp(self):
        test_validator.TestValidator.setUp(self)
        self.token=bytes(range(32))
        self.media=b'smb://192.168.1.3/'
        exe=os.environ.get('RARTURBO_WIRE_TEST')
        if not exe:
            self.skipTest('set RARTURBO_WIRE_TEST to compiled client to exercise C++ transport')
        self.exe=os.path.abspath(exe)

    def call(self, result, change=None, silent=False, corrupt=False):
        if change: change()
        with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as sock:
            sock.bind(('127.0.0.1',0))
            sock.settimeout(3)
            errors=[]
            def run():
                try:
                    q,peer=sock.recvfrom(1024)
                    if not silent:
                        r=respond(q,self.validator,self.token,self.media)
                        if r is None: raise AssertionError('C++ request authentication failed')
                        if corrupt: r=r[:-1]+bytes([r[-1]^1])
                        sock.sendto(r,peer)
                except Exception as e:
                    errors.append(e)
            t=threading.Thread(target=run)
            t.start()
            try:
                cp=subprocess.run([self.exe,str(sock.getsockname()[1]),result],check=True,
                                  text=True,capture_output=True,timeout=4)
                print(cp.stdout.strip(),flush=True)
            finally:
                t.join(4)
            self.assertFalse(errors)

    def test_wire_match(self): self.call('M')
    def test_wire_changed(self): self.call('X',lambda:(self.parent/self.names[35]).write_bytes(b'changed'))
    def test_wire_missing(self): self.call('X',lambda:(self.parent/self.names[35]).unlink())
    def test_wire_unavailable(self): self.call('U',self.record.unlink)
    def test_wire_timeout(self): self.call('?',silent=True)
    def test_wire_tamper(self): self.call('?',corrupt=True)

if __name__=='__main__': unittest.main()
