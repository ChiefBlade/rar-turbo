# Explicit offline migration prototype (not a released installer)

The existing pinned native .6 binary and legacy Preindex 0.2.3 are reused.
The CI fixture quiesces legacy via Kodi's addon API, shuts Kodi down,
creates a reviewed in-memory plan, backs up native settings and applies
it atomically to the disposable profile. It does not modify Kodi's
addon database or overwrite legacy settings/journal. XML v2/v4 supported,
preserving its version. Existing namespaced settings/journal, unknown
legacy settings, invalid values and stale plans fail closed. Worker,
full-library and publishing are disarmed; other allowed preferences
are mapped. Legacy version-bound retry journal is retained, not rebased
onto a different native package version. Offline rollback removes only
unchanged migrated keys, preserving subsequent native changes; conflicting
changes require review. Calling this prototype on a live/user profile is
not supported; orchestration and user-facing confirmation remain necessary.

Six local tests pass. CI 50612690223 failed safely before mutation due to
Kodi 22 profile XML version 4, corrected from pinned serializer source.
CI 50612946619 (a8afc9b8e33d18e120545a0cb5d5a8350df980d3) passed native
installation, baseline legacy worker / quiescence, offline migration,
actual repository upgrade to hybrid, disarmed worker, exact 180000-byte
read and 1234-byte seek, unchanged RTI digest, preserved native values
and legacy settings/retry, and offline removal of imported keys. Actual
native-only package rollback timed out, so legacy reactivation and final
restart remain UNVERIFIED. The repository did fetch the new index; the
previous upgrade logged Kodi pinning the old version 22.0.5.6000.
CI 50633763899 repeated the successful install/baseline/hybrid phases,
read-only confirmed exactly PIN_OLD_VERSION (2), and reached the explicit
UI-unpin path but the native-only repository upgrade still timed out.
Automatic package rollback is deferred by user decision, not a release
gate. Synthetic .6000/.6001/.6003 versions are test-only; the last is a
forward update, not a downgrade. No production release.

## Explicit offline preparation (locally tested, not a released installer)

`prepare_upgrade.py` wraps the validated migration plan. It previews the
operation, requires the operator to disable legacy Preindex and close
Kodi, and requires typing MIGRERA. Native settings, legacy settings and
any legacy retry journal are backed up byte-for-byte, with readback
verification, before settings are atomically migrated. Indexes are left
in place and never copied/deleted. Existing destinations, redirected
profile folders, changed sources and reused backup folders fail closed.
The legacy addon remains disabled; the integrated worker, full-library
scan and publication remain off until explicitly enabled. No addon
installation, database change or library scan is performed by this tool.

On Windows (the server's portable profile is normally
`C:\Kodi22\portable_data\userdata`), first save an independent profile
backup and the old addon ZIPs. Disable legacy Preindex in Kodi, exit Kodi,
and run the script with the actual userdata path and old/new package
versions, initially with `--preview`:

```
python prepare_upgrade.py --userdata "C:\Kodi22\portable_data\userdata" --source-version OLD --target-version NEW --preview
```

Replace OLD/NEW with the actual package/build versions; these are
operator-supplied labels, not package verification. Remove `--preview`
when ready to confirm. The program checks for Kodi.exe on Windows
unless explicitly handling a disconnected profile copy. For iOS only
use an independently backed-up, detached copy of the exact test app's
userdata with `--offline-copy --native-id vfs.rar`; actual IPA
packaging/signing and profile transfer still need verification. A fresh
profile without legacy settings needs no migration. Never run this
against a live/synced profile or upload the backup (settings may contain
private paths). Retain backups and the original native/legacy packages:
if a manual recovery is needed, close Kodi and use the original exact
settings backup only after checking that newer profile edits will not be
overwritten. Keep the existing RTI data. Manual package recovery has not
yet been validated on user devices; do not treat it as automated.

Nine local unit tests pass including preview/cancel, explicit confirmation
and exact backup, changed-source rejection, and backup-path rejection.
The Windows process check and iOS transfer remain unverified in actual
device use. No new CI, installation or binary build for this change.
