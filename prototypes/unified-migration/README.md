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
Pinned AddonInstaller.cpp can set PIN_OLD_VERSION and AddonUpdateRules.cpp
excludes entries with update rules from auto-update. Likely blocker,
not yet independently proven against the disposable DB. Prepared, not run: the offline runner reads the disposable Addons DB in
read-only mode and requires exactly PIN_OLD_VERSION (2). The controller
then selects the exact installed addon by ID in Kodi's addon browser,
uses the AddonInfo Auto update toggle (which clears rules via Kodi), and
requests the native-only repository update. Other rules fail closed.
The offline runner checks package identity and that rules are cleared.
No database writes or production changes. GUI flow and rollback are
UNVERIFIED; run the targeted migration CI only on explicit approval.
Synthetic .6000/.6001/.6003 versions are test-only; .6003 is a forward
update to native-only, not a proven downgrade. No production release.
Two CI attempts used in the previous work moment. A targeted rollback CI run is now approved; review its report separately before any further changes.
