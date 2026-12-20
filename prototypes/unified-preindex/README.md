# Integrated Preindex experiment — not a release

The first runtime A/B gate passed: [Kodi 22 RC2 Windows x64, run
50599681227](https://github.com/ChiefBlade/rar-turbo/actions/runs/50599681227).
Both the separate service and hybrid binary/Python addon started, read a
180,000-byte multipart stored RAR byte-for-byte, generated an RTI and
preserved a settings change on restart. The hybrid reported its own native
addon ID. Neither run tested Kodi's ZIP/repository installer.

This second experiment assembles a *new* directory from the native addon
and the exact experimental Preindex 0.2.3 source revision
`3a69ded3357c3d246cf0f9cb9b7b7b6766b0d18f`, based on
`28c5a3812710be5e065f54e7c67983e107112c90`. The latter revision corrects
only absolute Windows drive path identity (backslashes to forward slashes)
after the synthetic library test revealed an actual cache observation miss.
No general SMB/NFS/UNC or case normalization. No source native binary,
provider ID, original settings, dependencies or metadata change, except
addition of the secondary service extension and Python API requirement.
The six existing Preindex Python modules are copied verbatim; a small entry
point gives them namespaced settings in the native addon profile. The
local cache remains in the same native profile. The older separate
service's retry journal and settings are not copied or deleted.

The worker starts with indexing **off**, full library off, publication off,
and the existing bounded/idle-aware implementation unchanged. The new
worker does not perform work if the legacy service addon is enabled, Turbo
is off, or two RAR providers are enabled. Work already inside a VFS call
cannot be cancelled; a conflict gate is checked before future calls.
No surveillance of other processes or networks. This is intentionally a
conservative first integration, not the finished zero-configuration UX.

CI exercises the unmodified worker tests, assembly/guard tests, and a
disposable Windows Kodi profile with the actual worker. Phase 1 starts
with worker disabled; phase 2 enables full mode in an empty library and
requires completion of its real JSON-RPC pass. Phase 3 seeds a single
synthetic movie record into Kodi's own disposable SQLite database while
Kodi is stopped, removes the sole test RTI, and requires the actual worker
to find a valid RTI before the external test probe reads the archive.
Kodi itself may generate it during startup; in that case the worker must
recognize it rather than unnecessarily reindex. The diagnostic run
50601268661 demonstrated this after the Windows fix (1/1 indexed,
endpoint_unchanged=1, zero attempts); the initial too-strict test expected
exactly one worker-created index and timed out despite correct reuse.
Phase 4 restarts with the existing RTI and requires the same archive
to be recognized as unchanged without a new preindex listing. All phases
still do the independent byte comparison.

Next gates:
- Verify actual ZIP/repository installation, enable and disable, upgrades,
  no Python build fallback, compatibility with other addons and Kodi's
  stock RAR VFS. Never remove stock RAR automatically on real installs.
- Design an explicit, reversible migration of settings/retry state and
  legacy service retirement, with clear settings/status when blocked.
  On builds where hybrid is not viable, use a separate service installed
  through packaging/repository, but keep the native-only fallback.
- Exercise actual populated library (SQLite/MySQL, local, SMB, multiple
  roots, aliases, unavailable media, Android ARM32/ARM64, iOS signed
  app, Linux/ARM appliances and macOS where available), thermal and idle
  behavior, and safely enable with bounded sensible defaults.
- Keep optional shared publisher/server validation independent of these
  tests; no new IPA, package release or deployment here.
