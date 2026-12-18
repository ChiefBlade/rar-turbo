# RAR Turbo library preindex prototype

Separate optional Python service for the existing RAR Turbo 22.0.5.4 test instance. No C++ change, MySQL writes, direct SQL, media extraction request or iOS rebuild is required by this prototype. It queries movies, episodes and music videos through Kodi's local JSON-RPC API, deduplicates explicit RAR URLs and requests directory listings through Kodi VFS. Existing Turbo code is responsible for caching and eligibility.

Both background mode and full-library mode default to off. Limited mode attempts the configured number of archives once (default five, range 5–100 in steps of five), then resets the enable setting and shows a result dialog (after playback/scanning if necessary). The dialog counts listings and observations of matching local RTI records before/after each listing. Version 0.1.3 defaults to skipping matching existing records in limited mode, so each pass can attempt the next batch of archives without re-listing the skipped ones. The skip count is separate; skipped records are not revalidated. Turn off the new test-mode setting to repeat the first batch. Full-library mode does not skip existing records. Version 0.1.5 adds an advisory persistent retry journal (see below). One archive at a time; waits between operations and while playback or video library scan is active. A VFS request already in progress cannot be interrupted. Only full-library mode repeats after six hours while Kodi stays running; there is no guarantee of background execution while iOS suspends Kodi. Disabling the service setting prevents subsequent operations. Do not install on standard Kodi or enable full-library mode until device testing succeeds.

The listing counters indicate attempts, nonempty listings and empty/failed listings. Version 0.1.2 also looks up the expected 22.0.5.4 FNV-1a cache key under the vfs.rar profile directory, checks RTI1 magic, archive basename and CRC32, and compares file content digests before/after. New = matching record appeared, Updated = matching record bytes changed or an invalid record was replaced, Existing = same matching record already present, No matching record = lookup found no record, Unconfirmed = errors or invalid output. Existing is not proof of cache hit or source integrity; no matching record may reflect URL/key differences, and unrelated simultaneous activity could affect an observation. Elapsed time includes deliberate delays and pauses. The service never writes or deletes the cache. Some listings may be cached by Kodi or use unsupported RAR layouts. Persistent index creation requires the existing Turbo eligibility checks; compressed/multifile or unsupported names may not produce an index. Explicit rar:// library paths only; stacked paths, plain RAR sources not represented by these URLs, alternate video versions and other media types are out of scope initially. No private paths or errors are logged by this service (Kodi itself may log paths). No cache deletion or stale-record override. Full Open validation remains intact; a repeated listing does not prove that a changed middle volume has been checked. Incremental source-change detection and actual reader/cache-hit telemetry still need work.

Run host tests: `python -m unittest discover -s tests -p test_preindex.py -v` from repository root (or this prototype directory). Host tests mock Kodi; they are not device/runtime verification.

Device acceptance test (not yet run): install only on the separate test Kodi, enable limited mode, confirm an initially unindexed supported RAR root produces the existing persistent index saved log marker and a local RTI record, restart Kodi and verify restored marker and full Open validation; repeat playback while scanning, disable and verify no new work, and check heat/battery. Test a known unsupported archive and temporary network loss. Keep full library off until verified.

Version 0.1.4 adds an optional background progress indicator in limited mode only. It displays completed attempts relative to the selected limit, skipped records and newly observed records; it is not overall library completion. It closes when playback/scan is detected at a safe boundary or when processing ends. A currently blocking VFS call cannot be interrupted. Disable the enable setting to stop after the current operation. No dialog is shown for periodic full-library progress.

Version 0.1.5: locally persists SHA256 keys of unsuccessful archive roots (no raw URLs, paths or credentials). Missing matching records are deferred 24 hours; empty/failed or unconfirmed observations 15 minutes. This is a cooldown, not a permanent unsupported classification. An existing matching index takes precedence over deferral. Disable "Skip recently unsuccessful archives" to bypass cooldown for a pass; results still update the journal. Deferred skips consume no attempt budget and are counted separately. The journal lives in the service profile, is bounded, replaced atomically, expires entries, and is ignored when the vfs.rar version changes. Corrupt/unavailable journals fail open. No manual second worker: enable background preindexing to start a limited pass. Full-library mode remains opt-in and does not skip existing indexes, but respects unexpired retry cooldowns. Device validation pending.

## 0.2.0 experimental
- Existing limited mode retains the local RTI skip rules and retry journal, and now counts the entire deduplicated explicit RAR library at the end of the run. The indexed count means that a matching CRC/name record exists, not that every source volume is fresh. Pending/deferred/unknown are distinct; none is a definitive unsupported count.
- Opt-in full-library mode takes a read-only JSON-RPC snapshot each pass and checks first/last volume size and mtime using Kodi VFS Stat against the RTI1 record. Only valid matching endpoints skip listing. Changed/unknown endpoints are listed so native code can handle invalidation. Middle-only modifications with unchanged endpoints are not detected by this check; the native full Open validation still protects playback. Never deletes or rewrites RTI from Python. No guarantees about network timestamps on all sources.
- Automatic pass interval 30 minutes after completion; user-input inactivity gate defaults to 15 seconds (configurable 0–120 seconds). Playback/scanning remain unconditional inter-archive gates; blocked VFS calls cannot be interrupted. Full pass progress shows checked roots, not all source integrity; final nonmodal notification and log show total status. Limited mode shows total status in result dialog and still auto-disables.
- This remains an experimental local-cache addon; shared-cache support will require native format/path changes and a subsequent compatibility update. No device test yet.

## 0.2.1 development
One Python package for Kodi 22 with Python 3. Use a separate test profile.
Enable only vfs.rar.turbo on Windows or Android, turn on Turbo and restart
Kodi. Integrated iOS builds keep vfs.rar. The legacy ID alone cannot
distinguish stock from integrated Turbo. Do not run on stock vfs.rar.
Provider selection happens once per pass. Stop the service before changing
providers. Each provider has its own local cache and retry journal.
Start with five archives. No server publishing or full-library rollout.

## 0.2.2
Limited passes now stream pages until enough eligible archives are found.
Enable test_total to finish counting the entire collection after the test.
By default the dialog shows only test results. Full mode is unchanged.
Timing logs report library page count, cumulative JSON-RPC time and elapsed
time to first listing (-1 if none). Never send raw Kodi logs.

## 0.2.3 optional single publisher (development)
Use one server with a pre-created, private local output directory on a
filesystem with atomic same-directory replace. Grant only the server write
access. Clients must have read-only access. This exposes relative library
names and metadata to anyone who can read the directory. Do not put it
in a media scan path or use a public share. No database changes.

On the server leave native shared reading off. Enable Publish shared indexes
in the service only, map the exact credential-free media root (for example
smb://server/ to cover all its shares), and set Local output folder to
the local directory. Test with five and disable skip_existing to re-list
previously indexed items. No extra VFS upgrade needed for RTI1 on the server.
Publication counts are independent from local creation. Identical records
are skipped. A full pass also considers endpoint-unchanged records.
Publication validates every volume before replacing a changed record.
A lock directory serializes each key. An interrupted writer may leave a
.lock directory. Inspect it only with the publisher stopped. Never remove
another active writer's lock. A malformed or conflicting identity is left
untouched. No automatic deletion or pruning.

Readers require the native 22.0.5.6 development package. Configure its
Shared index category with the equivalent media root and the read-only SMB
path to that directory. Restart Kodi. Keep the service publisher disabled
on clients. Check for "RAR Turbo: shared index restored" on a local miss.
Roll back by disabling publishing and reading, then restarting. Copies
already imported remain ordinary local RTI1 files. Verify a small test
on hardware before any full pass.
