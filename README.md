# RAR Turbo

Experimental performance improvements for Kodi's RAR virtual filesystem, especially stored multi-volume archives on high-latency network connections.

## Status
Unmodified iOS baseline compiled, packaged and played on a separate device installation. The experimental volume index and reader passed boundary tests and 10,000 synthetic seek/read byte comparisons (Actions run 49125631825). Integration code now collects split headers during listing and routes eligible stored single-member archives through an indexed Kodi VFS reader. Size and modification-time checks are conservative but not cryptographic identity guarantees. Linux integration compilation and real RAR fixtures remain unverified; no optimized device build or measured performance improvement yet.

Next: validate integration, test actual RAR3/RAR5 archives and fallback, measure metadata-validation overhead, then build an isolated iOS test package.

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
