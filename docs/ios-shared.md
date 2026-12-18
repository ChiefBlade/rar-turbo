# Embedded RAR Turbo 22.0.5.6 for iOS ARM64

This test targets the separate Kodi 22 RC2 test app. The iOS workflow builds
only the VFS and its resources. It uses pinned Kodi and upstream VFS headers,
static UnRAR and TinyXML dependencies, and the same observer patch as Android
and Windows. The embedded provider keeps the vfs.rar ID and upstream 22.0.5 ABI.
The separate Android or Windows ZIP is unsuitable for this app.

Use the matching Windows test kit with the known Bonjour baseline. Keep a backup
of the profile and previous IPA. The kit verifies the manifest, replaces the
embedded framework binary, settings and English labels, preserves the app ID,
and leaves signing to Sideloadly. Reuse the same signing account and test ID.

Turbo defaults on for this test app. Read-ahead and shared reads default off.
Configure a trusted read-only shared index folder and matching media root.
Restart the app. Check a published archive absent from the local cache for
the info message "RAR Turbo: shared index restored". Verify playback and seeks,
then restart to check local reuse. Compare an unpublished archive and test a
disconnected share separately. No on-device results are implied by a CI build.
