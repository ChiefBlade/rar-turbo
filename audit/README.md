# RAR Turbo – Index Audit 0.5.2

Manual development/diagnostic add-on for the Windows server's Kodi 22 Hybrid
RAR Turbo 22.0.5.21. Same add-on ID as Audit 0.1.0; install as an update.
Understands RTI1, RTI2 and hierarchical RTI3 from native .18/.19/.20/.21. The four index helpers match that Hybrid package; record2.py is the shared decoder.

## Run

1. Turn off **Automatic indexing** in the native RAR Turbo
   settings, keep RAR Turbo enabled, and restart Kodi. Disable the older
   separate preindex service and stock RAR VFS if installed/enabled.
   Leave **Publish shared indexes** enabled with the actual publishing
   media root and local output folder on the server. Stop playback/library scans.
2. Install the ZIP via Kodi and run **RAR Turbo - Index Audit** under
   Program add-ons.
3. Choose:
   - **Retry missing indexes + diagnose remaining**: discover library once,
     inspect local/shared index files, retry only missing/invalid local
     indexes, publish absent/invalid shared copies if local record valid,
     and read physical headers of unresolved selected archives without a
     valid shared copy.
   - **Audit only**: original read-only coverage without media VFS access.
   - **Retry missing indexes only**: no physical header diagnostics.
   - **Diagnose missing local indexes only**: no native retry/publication.
4. Choose all targets or a 25/100-archive test batch when available.
   The report is saved to Kodi's Profile directory as
   `RAR-Turbo-Audit-YYYYMMDD-HHMMSS-ffffff.json`. Send that one file.
   Cancelling targeted work stops before subsequent operations and saves
   its observed partial results; an in-flight native or SMB call may finish
   first. Cancelling discovery has no index side effects and no report.

## Scope and safeguards

- Only unique RAR roots of Kodi video-library entries (not every folder on disk).
  Local and shared index inventory is not a full scan of physical media.
  A valid cache record means observed identity and CRC, not validated live source.
  Valid pairs are not re-opened. Diverging valid payloads are reported but not
  automatically replaced; unknown/unmapped states are not guessed.
- Uses the pinned native VFS listing and verified Publisher (all-volume metadata
  validation, atomic write, collision guard). Does not modify media, database,
  native settings or deferred-retry journal. Manual retries intentionally
  ignore deferred retry scheduling. No artificial two-second wait per target.
- Separate manual-run process lock, stops if playback, library scan, background
  preindexing or conflicting RAR provider is detected. No takeover of the
  service; restart with background disabled before starting.
- Physical RAR1.5–4.x header reader handles old and partNN names with
  bounded CRC-checked header reads and seeks over packed payload. It reports
  RAR5/SFX/encrypted/unsupported/broken layouts rather than claiming a native
  rejection reason. No extraction or full payload CRC verification. The special legacy stored-size case may read a bounded final-volume portion for CRC corroboration.
- Group signatures use structural features (host OS, unpack version, stored
  method, flags, size relation, split/numbering/CRC clues). One bounded
  representative per group and a compact record for each inspected archive.
  No raw archive URLs or passwords in output; basenames/library member names
  remain personal media inventory metadata.
- Report schema 3 retains earlier coverage keys: totals, exceptions,
  short/sample findings and historical retry entries. New fields include
  before/after counts, deltas, per-target results, timing, publication counts,
  and grouped header patterns. After counts refresh selected roots only;
  others retain their initial observed state. `complete` means selected batch
  completed, not whole library resolved; see `remaining_targets`.
- Auditing requires the existing native local index directory. Intended
  use is Windows server; live Kodi and SMB tests are still required.

## Offline validation

Run `python test_audit.py` from this folder. Uses synthetic RAR archives,
a VFS-shaped adapter for bounded physical diagnostics,
actual index/publisher helpers, simulated retry recovery/cancellation, and
optional previously generated synthetic native regression fixtures.
No Kodi runtime or Windows SMB environment is emulated in full.

## Package

Run `python package.py /absolute/path/script.rarturbo.audit-0.5.2.zip`.

## .19–.21 scheduler compatibility
Disable Automatic indexing before targeted Audit runs. The shared audit-manual.lock also prevents overlap with manual scheduler commands. Exclusions from .18 remain valid for the byte-identical .19–.21 native engine, after checking volume metadata. Tail CRC corroboration uses header CRC claims and a bounded final-volume read and never creates an index.
