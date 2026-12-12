# RAR Turbo

Experimental performance improvements for Kodi's RAR virtual filesystem, especially stored multi-volume archives on high-latency network connections.

## Status
Baseline compilation has succeeded twice. Run #3 verified an ARM64 Mach-O iOS dylib (Xcode 16.4, SDK 18.5, minimum iOS 12.0). Run #4 adds retention of the binary, source and license files, and dependency-size measurements. Device compatibility is not yet verified. No RAR algorithm changes yet. See [Actions](https://github.com/ChiefBlade/rar-turbo/actions) for live results.

Next: measure and cache compiled dependencies with exact toolchain/source keys, verify packaging and redistribution requirements, then test the unmodified baseline on a device. Planned first optimized version: 22.0.5.1, subject to version/ABI validation.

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
