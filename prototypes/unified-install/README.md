# Repository installation gate (experimental, no release)

Reuses the pinned Windows Kodi RC2 installer and native 22.0.5.6 binary and
unchanged Preindex source used by the green bundled experiment. The target
hybrid and legacy addons are **not** pre-registered or copied into Kodi's
addon paths. Only an independent test controller and a loopback repository
are optional bundled fixtures in a new disposable extraction; the official
repository is disabled in this isolated profile to prevent unrelated updates.
The original stock VFS is retained if present.

The two synthetic version numbers 22.0.5.6001 and 22.0.5.6002 differ only in
manifest version; neither is a release version. Kodi's normal InstallAddon
confirmation and repository updater must transfer the ZIPs from loopback,
install into portable_data/addons and resolve the native and Python API
dependencies. Installed files are compared against the ZIP byte for byte.
Tests cover enabled/disabled/re-enabled service lifecycle, restart, disabled
worker default, retained settings, byte-exact multipart listing/read/seek,
RTI persistence through update, actual legacy-service conflict and recovery,
and stock-provider conflict and rollback (only when real stock is present).
No archive is read with two providers enabled. Only synthetic local files;
no MySQL, SMB, user credentials or real media. Test logs are runner-only.
If stock is absent, the stock gate fails explicitly rather than passing on a
substitute. The test is not a GUI manual-install-from-ZIP test, and it cannot
establish installation on no-Python builds or other platforms.

Status: initial CI gate implementation, results pending. A passing run does
not authorize release, migration, or a new IPA.
