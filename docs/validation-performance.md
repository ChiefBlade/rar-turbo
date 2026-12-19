# Validation performance: next steps

## Findings from the pinned Kodi Piers revision

- `xbmc/platform/posix/filesystem/SMBFile.cpp`: `CSMBFile::Stat` locks `m_fileOperations.GetCriticalSection()`. The default libsmbclient implementation returns the shared `smb` critical section. Starting several add-on threads is therefore not a useful way to parallelize these stats on this implementation. Do not add concurrent SMB requests on speculation.
- `xbmc/platform/posix/filesystem/SMBDirectory.cpp`: `CSMBDirectory::GetDirectory` uses `smbc_readdirplus2` and attaches raw `DIR_PROPERTY_STAT_MTIME` and `DIR_PROPERTY_STAT_CTIME`. The visible date is converted to local time and can substitute ctime for missing mtime.
- `xbmc/addons/interfaces/Filesystem.cpp`: `CFileItemListToVFSDirEntries` exports only label, path, size, folder and converted date. The raw properties are not exported. The C++ `CDirEntry` constructor in `kodi/Filesystem.h` does not copy properties either. A standard add-on cannot safely equate that directory date with raw stat mtime. Do not replace checks using that date.
- `GetDirectory` requests `DIR_FLAG_NO_FILE_DIRS | DIR_FLAG_BYPASS_CACHE`; this is a promising route if raw metadata can be exposed with an explicit guarantee of completeness and equivalence to file stat.

## Candidate upstream enhancement (not yet implemented)

Expose raw regular-file metadata from the SMB directory listing through the existing VFS entry property mechanism (or a versioned API if necessary). Audit initialization, allocation/free and C++ copying, and all producers/consumers of VFSDirEntry. Do not reinterpret existing date semantics. Require a defined capability/metadata contract, matching raw size and mtime, unambiguous exact volume identity, complete fresh listing, supported backend, no duplicate/missing entries or ambiguous aliases. A missing capability or uncertain result falls back to the existing complete StatFile validation. A definitive mismatch rejects the index. Retain the per-volume open guard and existing fallback. Do not change the default Kodi installation or require a core patch for ordinary Turbo use.

Prototype against the pinned Kodi revision first. Include synthetic and real RAR4/5 tests, non-UTC timezone, DST, zero mtime, missing/changed middle volume, duplicate/ambiguous name, malformed/partial listings, old Kodi and unavailable share. Compare raw fields directly with StatFile on the same fixtures, measure actual SMB requests and elapsed time on LAN and WAN. If equivalent, propose the API enhancement upstream separately; only enable the optimized path when its contract is available and verified. Do not accept endpoint-only checks or a freshness TTL as equivalent to full validation.

## Current change

Trim ASCII space/tab/CR/LF at the edges of explicitly configured media and index roots. Preserve internal spaces and never trim archive names or SMB credentials. Existing validation and authentication rules remain. Regression tests cover the original leading-space issue and malformed paths. This does not claim to accelerate full validation.

## 2026-12-19: isolated batch-validation prototype

The existing directory entry properties route is unsafe with existing Kodi cores:
`CFileItemListToVFSDirEntries` allocates uninitialized entry structs and does not
initialize all property fields. Also, `CDirectory::GetDirectory` may read an
existing cached listing even with BYPASS_CACHE (it controls cache updates).
The SMB listing loop must distinguish normal EOF from errors and reject a partial
listing, including close failure. None of these guarantees exist in the current
add-on interface.

Kodi already has an optional versioned extension mechanism:
`kodi::addon::GetInterface(name, version)` delegates to
`Interface_Base::get_interface`; unknown interfaces return nullptr.
Prefer that mechanism to altering the existing VFS entry ABI. A draft contract
and caller adapter are in `src/RawDirectorySnapshotV1.h`. The name/version is a
proposal only, not a Kodi-provided interface. It uses a synchronous visitor,
with no ownership of Kodi allocations crossing the interface. A future core
provider must make a fresh, complete SMB raw-stat listing through the same
backend, credential and path resolution as StatFile, report exact filename,
regular-file status, original byte size and raw mtime (not ctime or local-time
conversion), cap the output and fail on errors or ambiguity. It should not
reuse or populate the normal Kodi directory cache. Check the underlying SMB
backend's stat equivalence and symlink semantics before claiming a match.

`BatchValidation.h` checks the candidate metadata for all volumes against the
index. It deliberately falls back on uncertain paths or entries: exact parent
identity (including auth context), simple ASCII names, no duplicate/case-fold
collisions, no aliases or encoded paths, bounded listing size, and positive raw
mtime. `Probe` is a shadow-only helper: it ALWAYS calls the original full
validator, regardless of the candidate result. No production call site or
settings have changed. No actual SMB provider is implemented or benchmarked.
The synthetic tests use 71 volumes and exercise a single snapshot, unavailable
capability, partial/malformed provider output, changed size/mtime, missing
volume, unsupported path, duplicate names, and a candidate match contradicted
by the full validator. Full validation remains authoritative.

Next: implement the provider in an isolated pinned Kodi checkout (SMB first),
test against real stat results and request traces (including non-UTC and DST,
different SMB servers and auth contexts, errors, changes during validation),
then run shadow comparisons on LAN and WAN. Only after equivalence and
compatibility are demonstrated should a release optionally use the batch
result. A regular Kodi build must continue to work without the provider.
