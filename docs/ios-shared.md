# Embedded RAR Turbo 22.0.5.8 for iOS ARM64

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

## Regression check for the embedded provider

The 22.0.5.6 iOS build omitted the Kodi API usage definitions normally supplied
by AddonHelpers. Despite exporting the entry points, it returned 0.0.0 for VFS,
GUI, general and filesystem. Discard that iOS kit. The 22.0.5.7 workflow passes
the same API usage definitions to the native version probe and the iOS compiler.
Update both the definitions and expected min/current pairs if dependencies change.
Keep the manifest and framework at upstream version 22.0.5 for this baseline.

## Shared SMB authentication (22.0.5.8)
The shared path still excludes credentials. Try Kodi authentication first, then optionally reuse the source URL login only for an exact matching SMB host. Separate username/password settings override the automatic attempts. Kodi may store add-on settings unencrypted; leave the fields blank where possible. The add-on logs only fixed diagnostic messages for mapping, open/read, header and payload validation; Kodi core debug logging may still include sensitive URLs. No on-device result yet.
