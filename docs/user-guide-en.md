# RAR Turbo – user guide

RAR Turbo is an independent modification of Kodi's RAR add-on. It indexes
supported stored (uncompressed), multi-volume RAR archives to reduce repeated
archive traversal when browsing folders, starting playback and seeking.
Unsupported archives use the original RAR handling, including temporary
extraction when required.

## Local and shared indexes

Local indexing works independently and needs no shared folder. The index is
saved in the add-on's profile directory, `addon_data/<addon-ID>/rarturbo-index/`
as an RTI file. Shared indexing is optional: a trusted server publishes RTS
files using the separate RAR Turbo Preindex service. Clients first try their
local index; on a miss they can read an RTS file and save a local copy. If the
shared file is unavailable or invalid, normal local discovery remains available.

An index is not proof of file integrity. Full metadata checks at playback
and the existing per-volume open checks remain enabled.

## Settings

| Setting | Meaning |
|---|---|
| Enable RAR Turbo | Indexed playback of supported archives. Off restores original behavior. Enabled by default for the separate iOS test build. |
| Read ahead (experimental) | Up to 128 KiB buffering for small sequential reads within one volume. Off by default; test before enabling. Separate from Kodi cache and SMB chunk size. |
| Allow compressed archives | Allow temporary extraction using Kodi's original RAR handling. Disabling may prevent playback of compressed archives. |
| Ask before unpacking large files | Confirm before temporary extraction of a large file. |
| Read shared indexes | Enable read-only shared index lookup on local cache misses. Off by default. |
| Media root (SMB) | Common root for source media, e.g. smb://server/ if there are multiple shares on that server. Must match the publishing mapping. No credentials in the path. |
| Shared index folder (SMB) | Trusted folder containing RTS files, e.g. smb://server/RarTurboIndex/. Clients require read access only. Not a media folder or the local index cache. |
| Reuse media SMB login on same server | When normal Kodi authentication fails, retry using the media URL's login only when the server address exactly matches. On by default. |
| Index SMB username / password | Leave both empty initially. Set separate credentials only if needed; they override automatic retry. Hidden display does not mean encrypted storage. |
| Archive passwords | Ask for archive passwords or try the five stored passwords when extracting encrypted RAR files. Unrelated to SMB credentials. |

Restart Kodi after changing Turbo or shared settings.

## Preindex on a server

The separate service can create local indexes and publish RTS files without
playing media. Begin with a limited test (Full library off), e.g. five or ten
archive attempts. If publishing existing local indexes, disable Skip existing
during the test. Enable Publish shared indexes on one trusted server, set
Media root and a writable local output folder, then share that folder read-only
with client accounts. Enable background preindexing and review the counts and
RTS files. "New" means new local index records, not published RTS files.

Skip existing applies to limited tests without revalidating the skipped
records. Skip recently unsuccessful archives observes the retry journal.
Test archive limit counts listing attempts rather than skipped items.
Idle delay waits for inactivity; playback and library scans pause work.
Show progress displays test progress. Full library totals may add time to a
small test by reading the rest of the library.

## Troubleshooting

- Check SMB access in Kodi's file manager.
- To test a shared read, shut down Kodi and back up/rename only the active
  local index folder; open a known published title.
- Debug markers: `shared index restored`, `persistent index restored`,
  `indexed reader active`, `validation checked=`, `shared timings`.
- Disable shared reading if necessary; local Turbo remains available.
  Disable Turbo for original RAR behavior. Restart after settings changes.
- Avoid posting logs with authenticated paths. Kodi itself can still log
  SMB URLs even when Turbo's own messages omit them.
- Keep cache and SMB settings unchanged during a performance comparison.

Original add-on: spiff and Kodi contributors. Turbo development: ChiefBlade /
RAR Turbo contributors. Independent project, not affiliated with Team Kodi
or RARLAB. Original licenses and notices remain applicable.

## Optional server validation (22.0.5.10 test)

Works on private IPv4 LAN or VPN without a Tailscale requirement. Requires a local media host and published RTS records. Disabled by default. Keep **Compare with normal validation** on until mappings and metadata are verified; then optionally test the faster path. Missing or unreachable server, invalid response or unpublished record use ordinary validation and local index cache. Per-volume read-open guards remain. Initially whole SMB host media root only. See [server setup](../prototypes/server-validation/LAN-VALIDATION.md). No internet port forwarding; use a separate random token, not SMB credentials.
