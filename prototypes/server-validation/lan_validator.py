# SPDX-License-Identifier: GPL-2.0-or-later
"""Optional LAN/VPN RAR Turbo validator. No SMB passwords or file data on wire.
Private network only; no internet port forwarding. HMAC authentication, not TLS.
"""
import argparse
import hmac
import ipaddress
import json
import os
import re
import socket
import struct
import time
from validator import Validator

PORT = 8769
REQUEST_SIZE = 124
RESPONSE_SIZE = 85

def secret_from_hex(value):
    if not isinstance(value, str) or not re.fullmatch('[0-9a-f]{64}', value):
        raise ValueError('require a separate random 32-byte token (64 lowercase hex characters)')
    return bytes.fromhex(value)

def valid_root(root):
    if not isinstance(root, str) or not re.fullmatch(r'smb://[a-zA-Z0-9_.-]+/', root):
        raise ValueError('media_root must be smb://host/ (whole SMB host, case sensitive)')
    return root.encode('ascii')

def respond(request, validator, secret, root):
    if len(request) != REQUEST_SIZE or request[:4] != b'RV1Q':
        return None
    mac = lambda data: hmac.digest(secret, data, 'sha256')
    if not hmac.compare_digest(mac(request[:92]), request[92:]):
        return None
    number = struct.unpack_from('!Q', request, 20)[0]
    result = validator.validate_tags(number, request[28:60], request[60:92], secret, root)
    code = {'match':b'M', 'mismatch':b'X', 'unavailable':b'U'}[result]
    reply = b'RV1R'+request[4:20]+request[92:]+code
    return reply+mac(reply)

def serve(config, secret):
    root = valid_root(config['media_root'])
    bind = ipaddress.IPv4Address(config.get('bind', '127.0.0.1'))
    # Never default to wildcard. LAN/VPN interface selected explicitly.
    if not any(bind in ipaddress.IPv4Network(n) for n in ('10.0.0.0/8','172.16.0.0/12','192.168.0.0/16','100.64.0.0/10','127.0.0.0/8')):
        raise ValueError('choose an explicit private IPv4 interface')
    validator = Validator(config['shared_folder'], config['shares'])
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.bind((str(bind), PORT))
        print('RAR Turbo: listening on configured private interface, UDP 8769', flush=True)
        # Limit expensive authenticated checks to 30/second globally. No response
        # to unauthenticated input. Requests and responses are smaller than MTU.
        window = time.monotonic()
        checks = 0
        while True:
            try:
                request, peer = sock.recvfrom(REQUEST_SIZE+1)
            except OSError as exc:
                # Windows can report oversize UDP datagrams or ICMP errors
                # as socket errors. Discard these rather than stop the service.
                if getattr(exc, 'winerror', None) in (10040, 10054):
                    continue
                raise
            now = time.monotonic()
            if now-window >= 1:
                window, checks = now, 0
            if checks >= 30:
                continue
            reply = respond(request, validator, secret, root)
            if reply is not None:
                checks += 1
                try:
                    sock.sendto(reply, peer)
                except OSError:
                    # Client may have gone away. No state was changed.
                    continue

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', required=True)
    args = parser.parse_args()
    with open(args.config, encoding='utf-8') as f:
        config = json.load(f)
    secret = secret_from_hex(os.environ.get('RARTURBO_VALIDATOR_TOKEN'))
    try:
        serve(config, secret)
    except KeyboardInterrupt:
        pass

if __name__ == '__main__':
    main()
