# Unified addon experiment (not a release)

Goal: one user-facing RAR Turbo install and one settings UI while preserving
native VFS fallback and optional background indexing. Kodi 22 RC2
(d686683a55d50e576dd282f53fb2bf9914931b38) allows multiple extension points
in one addon.xml. AddonInfoBuilder records all types, the first is primary,
AddonInfo::HasType can find secondary types, AddonBuilder constructs
CService for SERVICE and CAddonDll for VFS, and CAddon::LibPath chooses the
requested type's library. Service.cpp enumerates enabled SERVICE addons
and starts Python files. Source analysis is encouraging, not runtime proof.

## First decision gate

Use the existing Windows x64 22.0.5.6 native binary (not the iOS .10 binary)
and a small inert *probe*, not the full preindex service. Compare:
- Control: original native VFS and separate Python service.
- Hybrid: identical VFS binary, original provider ID, version, native
  dependencies and settings, plus Python service extension and Python API
  dependency. Keep the VFS extension first.

The disposable Windows RC2 harness extracts Kodi into new runner-temp folders,
pre-registers only the test addons as optional bundled addons (newly discovered
addons are ordinarily disabled), creates an isolated SQLite/default profile
and synthetic legacy multipart RAR; no real media, SMB or MySQL. Check
automatic service startup, Python self-ID, native shared setting visibility,
native byte-for-byte RAR reads and RTI generation in both variants, and
setting persistence after restarting Kodi. The probe is inert without an
explicit fixture marker. This does **not** test installing a hybrid addon
via Kodi's repository or ZIP installer. The old CI artifact is time-limited;
after expiry rebuild the same native revision, don't silently substitute
a different version. The runner may be unable to initialize a GUI/D3D
session; a missing result in both variants is inconclusive.

Manifest tests cover both provider IDs, Windows, Android, Linux, macOS and iOS
library declarations, and preservation of original metadata, settings and ABI
dependencies; they do not prove execution on those platforms. No existing
release branch or installation is modified.

## Next decision gates (not implemented)

1. If hybrid startup works on Windows, run isolated hardware tests on
   Android ARM32/ARM64, iOS ARM64 (bundled signed app; test upgrades and
   previously installed service), Linux x64 and ARM (including appliance
   distributions), macOS when available. Check install/enable/disable/update,
   restart/suspend/resume and correct binary selection on each supported
   Kodi API/version. Builds without Python must retain native-only support;
   never block basic RAR playback because a background worker is absent.
2. Integrate the existing Python preindex implementation as a separately
   testable module. Single settings owner with migration of existing values,
   no duplicate service workers or duplicate RAR protocol registrations.
   Do not begin a full scan merely because the package was installed.
   Introduce safe defaults (bounded, serial, cancellable at safe boundaries,
   idle/playback/scan aware, no ongoing work when disabled or unconfigured).
   Keep regular VFS indexing and reading independent of background work.
   Prevent stale cached settings across addon instances and restarts.
3. Preserve local-only, shared reader and designated shared publisher
   modes, and optional server-assisted validation. Reader/publication paths
   are distinct; don't implicitly convert credentials, shares, mount paths
   or SMB aliases. Test ordinary local files, USB, SMB, supported alternate
   access methods, multiple shares, LAN, routed VPN, offline/failing server,
   empty and SQL/SQLite libraries, no RAR & unsupported RAR. No requirement
   for Tailscale, SMB, another client, or a server for the local feature.
   Shared publishing is explicit; retain full integrity checks and fallback.
4. If a mixed binary/Python addon proves unreliable, use two packages behind
   one user-facing installation (a repository or platform-specific bundle).
   Keep native VFS usable independently, avoid circular dependencies and
   require compatible service versions for preindex functionality only.
   For an upstream proposal, do not make standard vfs.rar unconditionally
   depend on third-party Python code. Make optional enhancement/packaging
   choices explicit.
5. The 22.0.5.10 LAN/VPN validation improvement is separate and not yet
   verified on target hardware. Test it independently from changes to the
   packaging/lifecycle; an installer/service for the optional validator is
   a separate deliverable. Do not promise speedups without measurement.

No production settings, index format, native ABI, or IPA changed here.
