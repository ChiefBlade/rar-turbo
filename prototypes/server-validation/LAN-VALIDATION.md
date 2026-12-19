# Optional LAN/VPN validation (22.0.5.10 test)

This optional service performs all RAR-volume metadata checks on the host
which stores the media, in one small authenticated UDP exchange. It requires
neither Tailscale nor any other VPN, an internet server, TLS certificate,
or Kodi installation on the server. It works over a normal private routed
IPv4 network; VPN connectivity is also supported if the server is reachable.
Do not expose UDP 8769 to the internet. Firewall access should be limited
to the intended client addresses/private network.

It is **off by default**. With it off, absent, unreachable, wrong token,
unsupported media path or unpublished index, the existing local/shared
index rules and Kodi metadata checks remain. No positive result is cached.
The per-volume checks at actual read-open are unchanged. Only a fresh
authenticated match for the exact media mapping and RTI payload can bypass
the respective metadata check. The first release is IPv4, whole SMB host
mapping (e.g. smb://server/); other protocols and mappings use normal checks.
One token and mapping represent one trust group.

## Configuration

- Install Python 3.10+ on the trusted media host. Use a non-administrator
  account with read-only permissions to the published index folder and media.
- Copy config.example.json to config.json. Map each SMB share name exactly
  to its real local directory, matching the publisher's share tree. Set
  media_root to the identical whole-host SMB root in Kodi. No credentials in
  the root. Do not use any path substitution, SMB DFS, share alias or
  differing access view unless independently verified. Symlinks and Windows
  reparse points are deliberately unsupported; fallback remains.
- Set bind to the private IPv4 address of the server you want the clients
  to reach (loopback is for tests only). To use both interfaces, run separate
  instances bound to each address as appropriate, or route to the LAN address.
- Generate a separate random token: `python -c "import secrets; print(secrets.token_hex(32))"`.
  Set RARTURBO_VALIDATOR_TOKEN in the service's environment, not the public
  repo or configuration template. Keep it private; do not reuse SMB passwords.
- Start `python lan_validator.py --config config.json`. Leave the existing
  publisher in place; only already published RTS records can be validated.
- In Kodi, enable Server validation and enter the private address + token.
  Keep **Compare with normal validation (test mode)** on at first. Test
  several different archives on each client, changed/suspect files, LAN/VPN,
  and check debug logs for `server shadow agrees=1`. No bypass occurs in
  comparison mode. Any observed disagreement disables server checks for the
  running add-on. Do not turn comparison mode off if results disagree.
- After verifying the mapping, switch comparison mode off to test the
  accelerated path. Check for `server validation result=1 elapsed_us=...`.
  Restore comparison mode or disable the service immediately if anomalous.
  Compare full playback logs with 22.0.5.8/22.0.5.9.

## Wire and security

Authenticated request: RV1Q, 16-byte random nonce, 8-byte big endian FNV
RTS filename locator, HMAC-SHA256 of K + exact root + newline + relative key,
HMAC-SHA256 of I + exact RTI bytes, HMAC-SHA256 of all preceding bytes.
Response: RV1R, echoed nonce, request MAC, one-byte status M/X/U,
HMAC of response prefix. Total sizes 124/85 bytes. FNV is **only** a locator;
the full keyed identity, exact payload and full MAC must all match.
No raw filenames, content, token or SMB credentials are sent. The locator
and result are not encrypted; network observers can see those and traffic
timing. This is authenticated metadata, not content encryption. It is not
a public service. The trusted administrator must ensure Kodi really reads
the mapped directory with appropriate permissions, and protect the token
and local publisher directories. Existing size/mtime checks are not a
cryptographic guarantee that unchanged metadata means unchanged bytes.

The client uses a connected nonblocking socket and 750 ms wait; after a
bad/missing response it avoids further requests for 30 seconds. A signed
unavailable response does not trigger a timeout backoff. No retries within
one operation. Local indexes and media paths are not modified by the service.
