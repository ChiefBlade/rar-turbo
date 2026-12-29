# RTI2 development: Windows Hybrid 22.0.5.17
Baseline: native .16 (915cf91), original pinned preindex worker unchanged except
`cacheprobe.py`, `incremental.py` and the new `record2.py`. Old RTI1 remains
the default for one split member; new UTF-8 flat names are round-trip checked.
RTS1 retains the same wrapper / identity; RTI2 is a new inner record.
Old readers reject RTI2 and use ordinary RAR fallback. Do not delete RTI1 files.
The updated manual audit 0.3.0 must be used for coverage and manual publishing.

RTI2 is the *complete* archive listing for bounded, flat, nonempty, Stored
multi-member archives. Each member has an exact independently validated
extent chain, including single-volume sidecars. It is not a preferred-member
filter. All names, extents and native list order/count/size must agree.
Global physical extents are nonoverlapping, volumes cannot reappear out of
order, and each unique volume has consistent file identity. Restoring RTI2
checks every volume's size/mtime before returning any synthesized listing.
The existing read path validates the selected member's extents before open.
Compressed, encrypted, solid, directory, redirect, ambiguous paths, empty
members and inconsistent size chains use native fallback. No broadening of
the .16 legacy-size exception. Do not infer native causes solely from audit
header groups.

RTI2 format (little-endian unsigned 64-bit integers, bounded lengths/counts):
magic, length-prefixed archive basename, member count, repeated
(length-prefixed UTF-8 name, total logical length, extent count, repeated
[ASCII volume basename, physical offset, length, physical size, mtime]),
CRC32 in uint64 tail. No credentials or absolute paths. CRC is corruption
detection, not authentication. Shared folder must remain trusted/read-only
for client accounts. Record2 Python decoder checks the same physical
structure and returns unique volume metadata for existing Publisher.
Existing helper scheduling, atomic shared publication and UI are unchanged.

Validation: cross-language codec, overlap/repeated-name/mtime rejection,
legacy stored size regressions, real RAR VFS lifecycle / sidecar/shared
restore and Unicode fixture in Linux CI; device testing pending.
