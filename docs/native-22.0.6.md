# Native 22.0.6 development
Do not merge into main until byte-exact and device acceptance tests pass. Baseline 22.0.5.4 stays intact.

Windows x64: start with additive CI for the existing native baseline, built against the same pinned Kodi and RAR revisions as iOS. The initial ZIP is a binary addon for compatible Kodi 22 x64, not a standalone Kodi installer. Validate on a separate portable Kodi profile before use with any shared databases. Keep original addons/profile untouched. Windows CI validates PE architecture and packages source/licences. No paid macOS jobs triggered by this branch.

Planned changes and acceptance gates:
1. Opt-in Turbo setting. Off must restore upstream behavior for listing, open, stat and seek; clear session metadata on restart, never disrupt active reads. Test fallback byte equivalence and on/off.
2. Multi-member indexing. Requires a versioned record and complete member list; never fabricate a partial directory or bypass compressed/solid/encrypted fallback. Test ISO+MDS and mixed-member fixtures, split extent validation, RAR4/RAR5.
3. Faster validation. Preserve full size/mtime validation before indexed Open and per-volume read-open guards until stronger equivalence is measured. Compare cold/warm RPC counts and exact reads; do not substitute directory timestamps for raw stat.
4. Shared cache. Opt-in, local fallback; credential-free explicitly mapped share identities for Windows local vs iOS SMB, per-key atomic publishing with unique temp files, bounded decoder, no cross-device overwrite of newer generation, trusted cache writer/ACL. Shared metadata must never be treated as authorization or content integrity. Test missing/disconnected share, malformed/concurrent/stale records, path alias collision, cross-device reads. No SQL changes. Preindex integration must understand new record versions.
5. Read ahead and network optimization. Bound buffers, cancel/flush on seek/close, benchmark before enabling; no concurrent SMB calls by default. Keep fallback and byte-exact tests.

Windows first, iOS only once native gates pass. Windows workflow baseline is not a 22.0.6.0 release.

## Separate provider packaging
The development ZIP uses vfs.rar.turbo with its own settings section and profile.
Keep rar:// and existing library paths. Disable stock vfs.rar before enabling
Turbo, enable the Turbo setting and restart Kodi. Never run both providers.
Rollback by disabling Turbo, enabling stock and restarting. No cache migration.
The packager accepts staged Windows and Android builds. Android ARM64 still
requires a real NDK build and runtime testing. iOS remains unchanged.

## Android compatibility and optional sharing
Build against the Kodi process ABI (ARMv7 or ARM64), including on 64-bit
hardware running 32-bit Kodi. Require device tests for >4 GiB files and
seeks past 2 and 4 GiB before proposing upstream. Android API 26 minimum
for these development builds.

Shared index is a separate per-profile preference, off by default. Local
Turbo and local Preindex must work without any shared folder, shared
settings or database. Off means no shared cache probes, reads or writes,
even if a previous path remains configured. Turning off must leave local
and remote records intact. When enabled, default to reader only. Require
explicit writer selection and share mapping for server publication.
On absent, inaccessible or invalid shared records fall back to local
operation. Test off with a configured, unreachable share and assert zero
shared I/O. See the development implementation below.

22.0.5.5 standalone package revision removes archive and member paths from
upstream VFS diagnostics, including stderr. Kodi core and other add-ons
can still log private data. Do not share unfiltered logs.

## 22.0.5.6 optional reader
The Shared index category is disabled by default. Local RTI1 hits always
win. Set Media root to the explicitly mapped local prefix, e.g.
smb://server/ or smb://server/movies/ and Shared index folder to the
trusted read-only folder exported by Preindex 0.2.3. Never enter logins.
Use a separate folder for each mapped tree. Restart after changes.
For the same SMB paths on both hosts use identical roots. For aliases,
everything below the two roots must match byte for byte including case.
For a first test, use five items and a client without those local records.
Look for "RAR Turbo: shared index restored" in the client's info log.
No network probes for shared indexes occur when disabled.

The file rts1-<decimal FNV1a64 of relative UTF-8 path>.rts contains
RTS1, LF, the exact relative path, LF and one bounded RTI1. No source
server, login or parent taken from the record is used to open media.
Credentials are stripped before mapping. Ambiguous paths including percent
escapes are skipped. The publisher must be trusted. The filename hash
only locates a candidate. The relative path must match exactly. CRC32
detects accidental corruption of the inner record and is not authentication.
Listing checks both endpoints before local import. Full validation on open
and per-volume guards remain. If validation fails, skip cached listings
until re-indexed in this session. Missing or bad records fall back to
archive discovery. A disconnected SMB server may incur a Kodi VFS timeout.
Hardware and live SMB acceptance are pending. No iOS package change.
