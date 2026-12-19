# RAR Turbo

Experimental performance improvements for Kodi's RAR virtual filesystem, especially stored multi-volume archives on high-latency network connections.

## User guide

[Svenska](docs/user-guide.md) · [English](docs/user-guide-en.md)

## Optional LAN validation (22.0.5.10 candidate)
A private IPv4 LAN or VPN can use the optional authenticated server validator to replace repeated source-volume stat calls with one fresh all-volume check. Disabled by default, comparison mode on by default. Local/shared index and per-volume read guards remain. See [server setup and limitations](prototypes/server-validation/LAN-VALIDATION.md). Awaiting actual Kodi device verification.

## Status
Version 22.0.5.8 has been verified on iOS with local and shared persistent indexes, including over a remote connection. 22.0.5.9 is the next test build with clearer settings, whitespace handling and shared phase timings. Batch validation remains an isolated prototype; full validation remains active. Linux integration run 49351122174 passed real RAR4/RAR5 fixtures, small-stack VFS lifecycle, byte comparisons, fallback checks and sanitizer unit tests. Device tests confirmed indexed seeking; startup latency remains a target. Persistent indexes are now available; existing size/mtime checks are not cryptographic identity guarantees.

### 22.0.5.3 development
- Measure full validation duration and number of checked extents without logging paths.
- Kodi's pinned SMB implementation obtains raw metadata via readdirplus2, but the addon directory interface exposes only size and a converted timestamp (which can substitute creation time). It does not expose the raw stat properties. Do not substitute this timestamp for raw modification time, or silently reuse stale validation results.
- Retain full validation and per-volume read-open checks until a safe alternative is demonstrated. SMB stat operations also use the SMB implementation's critical section, so parallel callbacks are not assumed to reduce latency.
- Add warm-index changed/missing continuation rejection and recovery coverage; current Linux CI pending.
- Persistent index and first-listing optimization are subsequent milestones.

## Baseline
- Kodi: `d686683a55d50e576dd282f53fb2bf9914931b38` (22 RC2).
- Candidate upstream vfs.rar: `76c0bc985b58d72dc541428a8b2918efc8b26d0a` (Piers, version 22.0.5). Exact release-build revision not established.
- First target: iOS ARM64, unmodified addon.
- Standard free public-repository runners only; no signing credentials, private logs, or personal data in this repository.

## Milestones
1. Configure CI and compile the unmodified addon using pinned sources.
2. Inspect architecture, platform, ABI, dependencies and packaging.
3. Verify isolated device installation and rollback.
4. Implement indexed seeking with safe fallback, only after baseline validation.
5. Test byte-exact reads and seeks using synthetic archives, then benchmark real-world performance.
6. Evaluate persistent index validation and caching.

## Upstream and licensing
Independent project; not affiliated with Team Kodi or RARLAB. Upstream: https://github.com/xbmc/vfs.rar and https://github.com/xbmc/xbmc. Original licenses apply to upstream code; preserve all notices and UnRAR terms. Verify redistribution requirements before distributing binaries.
