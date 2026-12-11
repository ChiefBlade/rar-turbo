# RAR Turbo

Experimental performance improvements for Kodi's RAR virtual filesystem, especially stored multi-volume archives on high-latency network connections.

## Status
Baseline feasibility only. The experimental iOS build script is committed at `scripts/build-ios-baseline.sh`. It has not yet been run. No RAR algorithm changes or device installation yet.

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
