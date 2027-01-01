# RAR Turbo 22.0.5.20 – indexing and usability
Native engine and RTI1/RTI2/RTI3 codecs are unchanged from Windows .18.
The Windows release can be reproduced from the pinned, SHA-256 verified .18 Hybrid
with scripts/repack-windows20.py. CI can also assemble from the exact pinned
native/assembly inputs using scripts/package-legacy-size-hybrid.py.

## Preindex
- Automatic indexing defaults OFF, including users who enabled the old test worker.
- Interval 1–168 hours (default 24), relative to the last completed/canceled run.
  If not yet run or due, start while Kodi is idle. No wake-up of a stopped Kodi.
  Failed/interrupted passes retry after 15 min if automatic indexing remains enabled.
- Index now queues an incremental pass even with automatic off. Starts without idle delay when local playback and video library scans are inactive.
  Idle delay gates only the initial automatic start; menu navigation, pointer movement,
  and settings dialogs no longer pause ongoing indexing. Playback and library scans still pause it. Cancel stops after
  the current non-interruptible VFS operation; previously completed files remain.
  An interrupted manual pass is not automatically resumed unless automatic mode is on.
- Default fast pass is based on local index-file existence/size, not source validation.
  Existing local records with absent/older shared copies may be published after
  the unchanged Publisher validates them. Actual playback still validates metadata.
  Check existing indexes runs the slower record/endpoint verification path;
  optionally enable Check existing indexes automatically for scheduled passes.
  RTI1 first/last endpoint, RTI2/3 all volume metadata. No file removal.
- Source paths, credentials, or payloads are not stored in control files.
  Same OS advisory lock as Index Audit prevents concurrent job execution.
- Reuse compatible .18 exclusion journal, recheck all volume metadata for known
  exclusions. Library subtitle references are metadata-based, never media edits.
- If the special old Win32 stored mismatch occurs, inspect complete headers,
  combine prior volume CRC claims and read bounded logical final-volume bytes
  (max 64 MiB) to compare against final declared CRC. A match classifies as
  stored_tail_crc_match; this does NOT enable truncated index creation. No full
  previous volume CRC validation is performed, so unsupported cases stay fallback.
- Automatic/Index now runs only if exactly one RAR provider is enabled, Turbo on,
  separate legacy service off. Local Kodi activity only; other devices playing
  over SMB are not detected. Client automatic settings are off by default.

Audit 0.5.1 supports the same lock, classifications and native engine namespace.
No full library media rescan or existing index deletion is required.

## User interface
- English and Swedish labels and setting help, scrollable status summary and separate detailed statistics.
- In-addon Help & About with bilingual user guide, changelog, original author spiff, ChiefBlade and AI assistance from OpenAI ChatGPT.
- No native engine changes; existing .18/.19 indexes, settings and classification journal remain compatible.
