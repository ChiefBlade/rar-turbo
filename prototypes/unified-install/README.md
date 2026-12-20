# Repository installation gate (experimental, no release)

Reuses Windows Kodi 22 RC2, native 22.0.5.6 artifact and unchanged Preindex
0.2.3 source from the green bundled experiment. In a new disposable
extraction, only a controller and loopback repository are pre-registered.
Turbo and legacy are installed by Kodi's normal InstallAddon confirmation
and repository updater; installed package files and HTTP ZIP transfers are
checked. The official repository is disabled in this isolated profile.
The local index uses SHA256 (Kodi's FetchIfChanged does not fetch an
index without checksum); the update setting is general.addonupdates.
Loopback HTTP is a test transport, not a production recommendation.

Use `run.py --gate core` or `--gate stock`. CI runs independent matrix jobs
so the stock job can be retried without repeating the core job. Stock is
retained if bundled; otherwise the exact official 22.0.5 Windows x64 ZIP
from Kodi's repository is fetched with its verified SHA256. No stock
replacement is built from Turbo. The synthetic version numbers
22.0.5.6001 and 22.0.5.6002 differ only in manifest version, not binary;
they are NOT release versions.

## Verified / outstanding

[Run 50607241473](https://github.com/ChiefBlade/rar-turbo/actions/runs/50607241473),
test code bd1e2aeb4d1ac3776248819305e5ff2f1843a633:

- **Core: PASS.** Two packaging/comparison unit tests; install, disable,
  enable and restart the actual service; safe disabled-worker default;
  hybrid-to-hybrid update via Kodi's repository. All installed files
  (88/88/9), ZIP transfers, settings persistence, 180000 bytes and 1234
  seek bytes, unchanged RTI digest, actual legacy-service conflict and
  resumed indexing after legacy disabled.
- **Stock: partial / FAIL.** Exact official stock install, two clean
  stock-only baseline boots, intended dual-provider conflict (worker
  standby; no ambiguous archive reads), Turbo disable/restart and
  stock-only sequential read all passed; original stock package bytes
  and unchanged Turbo RTI verified. Stock returns incorrect seek bytes
  even before Turbo installation: seek after EOF returns 1234 wrong bytes,
  fresh-handle seek returns 61 wrong bytes. After rollback, the after-EOF
  digest matches the clean baseline, but the fresh-handle wrong payload
  digest differs from BOTH independently repeatable clean baselines.
  This is not a verified byte-equivalent stock rollback. Keep the strict
  gate red; do not infer a new stock seek-correctness failure or assume
  nondeterminism without a control. Compare stock-only provider selection,
  archive/volume hashes and a fresh stock-only profile after rollback
  in an isolated stock job; no core rerun or native change on speculation.

No manual GUI install-from-ZIP, native-only-to-hybrid migration, hardware
or no-Python runtime acceptance yet. Kodi treats mandatory xbmc.python
as a magic platform API dependency, not an installable Python runtime;
keep native-only on unsupported builds. A package change needs its own
version; do not publish distinct payloads with the same addon ID/version.
Reversible migration, channel policy and conflict UI remain separate gates.
No release, production settings, native engine changes, or IPA.
