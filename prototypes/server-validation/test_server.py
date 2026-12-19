# SPDX-License-Identifier: GPL-2.0-or-later
import http.client
import json
import threading
import unittest
from server import make_server


class FakeValidator:
    def validate(self, key, digest):
        return 'match' if key == b'Films/movie.rar' and digest == bytes(32) else 'unavailable'


class TestServer(unittest.TestCase):
    def setUp(self):
        self.token = 'ab'*32
        self.server = make_server(FakeValidator(), self.token)
        self.thread = threading.Thread(target=self.server.serve_forever, kwargs={'poll_interval': .01})
        self.thread.start()
        self.request = {'key': b'Films/movie.rar'.hex(), 'digest': '00'*32, 'nonce': '01'*16}
    def tearDown(self):
        self.server.shutdown()
        self.thread.join()
        self.server.server_close()
    def post(self, auth=True, body=None, path='/v1/validate'):
        conn = http.client.HTTPConnection(*self.server.server_address, timeout=2)
        headers = {'Content-Type': 'application/json'}
        if auth: headers['Authorization'] = 'Bearer ' + self.token
        try:
            conn.request('POST', path, body if body is not None else json.dumps(self.request), headers)
            r = conn.getresponse()
            return r.status, json.loads(r.read()), r.getheader('Cache-Control')
        finally:
            conn.close()
    def test_match(self):
        self.assertEqual(self.server.server_address[0], '127.0.0.1')
        self.assertEqual(self.post(), (200, {'version': 1, 'nonce': '01'*16, 'digest': '00'*32, 'result': 'match'}, 'no-store'))
    def test_no_auth(self): self.assertEqual(self.post(False)[0], 401)
    def test_bad_request(self): self.assertEqual(self.post(body='{}')[0], 400)
    def test_large_request(self): self.assertEqual(self.post(body='x'*25000)[0], 400)
    def test_wrong_path(self): self.assertEqual(self.post(path='/wrong')[0], 404)
    def test_wrong_token(self):
        self.token = 'cd'*32
        self.assertEqual(self.post()[0], 401)
    def test_unavailable(self):
        self.request['digest'] = '03'*32
        self.assertEqual(self.post()[1]['result'], 'unavailable')


if __name__ == '__main__': unittest.main()
