# SPDX-License-Identifier: GPL-2.0-or-later
"""Experimental validation listener. Loopback-only behind a private TLS proxy.
Do not expose to the public internet. No Kodi client trusts this yet.
"""
import argparse
import hmac
import json
import os
import re
from http.server import BaseHTTPRequestHandler, HTTPServer
from validator import Validator

MAX_REQUEST = 24 * 1024
HEX = re.compile(r'^[0-9a-f]+$')


def decode_request(data):
    obj = json.loads(data)
    if not isinstance(obj, dict) or set(obj) != {'key', 'digest', 'nonce'}:
        raise ValueError('bad request')
    for k, length in [('key', 16384), ('digest', 64), ('nonce', 32)]:
        value = obj[k]
        if (not isinstance(value, str) or not 0 < len(value) <= length or
                len(value) % 2 or not HEX.fullmatch(value) or
                (k != 'key' and len(value) != length)):
            raise ValueError('bad field')
    return bytes.fromhex(obj['key']), bytes.fromhex(obj['digest']), obj['nonce']


def make_server(validator, token, port=0):
    if not isinstance(token, str) or len(token) != 64 or not HEX.fullmatch(token):
        raise ValueError('require a separate 32-byte random token in hex')
    expected = ('Bearer ' + token).encode('ascii')
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass  # do not log archive names, credentials or URLs
        def setup(self):
            super().setup()
            self.connection.settimeout(4)
        def reply(self, status, value):
            payload = json.dumps(value, separators=(',', ':')).encode('ascii')
            self.send_response(status)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Cache-Control', 'no-store')
            self.send_header('Content-Length', str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
        def do_POST(self):
            if self.path != '/v1/validate':
                self.reply(404, {}); return
            auth = self.headers.get_all('Authorization') or []
            if len(auth) != 1 or not hmac.compare_digest(auth[0].encode('latin1'), expected):
                self.reply(401, {}); return
            try:
                lengths = self.headers.get_all('Content-Length') or []
                if len(lengths) != 1 or self.headers.get('Transfer-Encoding') is not None:
                    raise ValueError('bad framing')
                length = int(lengths[0])
                if not 0 < length <= MAX_REQUEST or self.headers.get('Content-Type') != 'application/json':
                    raise ValueError('bad size/type')
                data = self.rfile.read(length)
                if len(data) != length:
                    raise ValueError('short body')
                key, digest, nonce = decode_request(data)
            except (ValueError, TypeError, OSError):
                self.reply(400, {}); return
            status = validator.validate(key, digest)
            self.reply(200, {'version': 1, 'nonce': nonce, 'digest': digest.hex(), 'result': status})
    return HTTPServer(('127.0.0.1', port), Handler)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', required=True)
    args = parser.parse_args()
    with open(args.config, encoding='utf-8') as f:
        config = json.load(f)
    validator = Validator(config['shared_folder'], config['shares'])
    server = make_server(validator, os.environ.get('RARTURBO_VALIDATOR_TOKEN'), int(config.get('port', 8768)))
    print('RAR Turbo validation prototype: loopback only', flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == '__main__':
    main()
