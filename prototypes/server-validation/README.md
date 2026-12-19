# Optional server validator (prototype, not a release)

Goal: replace one remote stat per RAR volume with one authenticated request to a server which can stat the same files locally. The server validates **all** extents, not just endpoints. No new Kodi core is required if a suitable client transport can be implemented. Kodi's normal local and shared paths remain available, including installations with no service at all. The server and client must be configured explicitly; no automatic discovery or dependency on Tailscale. Windows/Linux with Python 3.10+ and local mounted media are the initial target. NAS/container deployment can be considered later. A server unable to see the same files locally must not be used.

## Security and verification boundary

This experiment is not production-ready. It is a read-only loopback HTTP listener behind an independently authenticated, private HTTPS reverse proxy. Do not expose it directly on LAN/WAN or use public forwarding. Use a distinct random token, not SMB credentials. The trusted administrator configures the mappings; all client-visible shares must be explicitly permitted for that token. Do not run the service as administrator. The service assumes trusted local media and index directories (no concurrent hostile local rename/symlink attacks). Symlinks and Windows reparse points are rejected; unsupported names, missing records, unrecognized shares and access errors cause ordinary validation fallback. Only relative RTS identities are accepted; no absolute client paths. A deployment with more than one trust group requires token-scoped mappings before release.

Example configuration (illustrative, adapt local paths to actual shares):

```json
{"shared_folder":"D:/KodiIndexes","shares":{"Films":"D:/Films","Series":"E:/Series"},"port":8768}
```

Run `python -m unittest -v` here to test. The development listener is `python server.py --config config.json` with environment variable `RARTURBO_VALIDATOR_TOKEN` set to 64 lowercase hex characters generated from 32 random bytes. The listener binds 127.0.0.1 only. A trusted proxy must use verified TLS with private access control, no redirects and no caching. This is not an installation instruction for end users yet.

Protocol v1: POST `/v1/validate`, `Content-Type: application/json`, Authorization bearer token, object containing `key` (hex of exact relative RTS identity), `digest` (hex SHA-256 of exact RTI1 already held by client), `nonce` (32 hex characters, fresh per request). Returns JSON `version`, `nonce`, `digest`, `result`. Only an exact authenticated fresh response for the expected record is a candidate; `mismatch`, `unavailable`, unexpected responses or any error must fall back. The service checks a trusted published RTS record and its CRC, exact key and digest, sizes and raw whole-second mtime of every extent. It does not open the media or modify the indexes. It cannot validate an unpublished local record.

Before enabling a speed path: build a client with verified HTTPS, no cross-host redirects, bounded deadline, secure secret handling and strict response parsing; bind the configured SMB media tree to the same server/share identity (including substitutions, aliases and account visibility); compare against all existing Kodi StatFile metadata in shadow mode on Windows/Linux/NAS as appropriate, including timezones and changed middle volumes. Continue the existing full validation and per-volume read checks during testing. The metadata mechanism is not cryptographic content identity, same limitation as existing RTI. Measure real Tailscale and LAN latency; synthetic timings are not end-to-end playback results. A failed or slow service must not cause repeated timeouts on every listing.
