# Stock rollback diagnostic — no native changes

Run 50610566142 (test commit 5fdf856d8535dec6b923cfb95d318b00fc74866b)
ran only this Windows diagnostic, not core. All eight Kodi phases passed.
The final reporting step failed on an undefined constant; corrected and
verified locally against the actual recorded phase results, not rerun.

The exact same stock DLL (SHA256 d67007cf3de81d13bdf73925ac94c67d82e3bd538056e102b44c5f47a04e8133)
was observed loaded during reads before Turbo, after rollback, and in a new
stock-only portable profile after rollback at the same archive path. Turbo
DLL was not loaded. All fixture hashes stayed unchanged; installed stock
ZIP and sequential read matched. Stock seek after EOF still produces
1234 wrong bytes; fresh seek produces 61 wrong bytes. Three fresh seeks
before Turbo had three different hashes; in the new clean profile they
had two. Both clean profiles have no Turbo installed. The primary rollback
seek outcomes match the new clean profile exactly; the original strict
comparison against just one clean boot does not. Applying the EXISTING
stock comparator offline to the two clean profiles and rollback passes
the baseline comparison, not seek correctness. Some bad outputs were
located at other offsets in the synthetic archive; no cause proven.
No evidence of a new rollback seek-correctness regression. Original stock
job remains red; integrate the independent clean-profile control when
the stock gate is next exercised, without weakening correct-byte checks.
No release or repeat CI needed just to repair reporting.
