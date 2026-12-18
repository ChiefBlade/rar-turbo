# SPDX-License-Identifier: GPL-2.0-or-later
"""Read-only library discovery and serial VFS prewarming."""
import json
from cacheprobe import COUNTERS, classify
from urllib.parse import unquote

PAGE_SIZE = 200
LIBRARIES = (("VideoLibrary.GetMovies", "movies"),
             ("VideoLibrary.GetEpisodes", "episodes"),
             ("VideoLibrary.GetMusicVideos", "musicvideos"))


def archive_root(path):
    """Preserve Kodi's encoded archive identity; never reconstruct credentials."""
    if not isinstance(path, str) or not path.lower().startswith("rar://"):
        return None
    host, sep, member = path[6:].partition("/")
    if not sep or not host or not member or "|" in path:
        return None
    # Require a percent-encoded archive URL/path, not a nested VFS container.
    source = unquote(host)
    if not source.lower().endswith(".rar") or source.lower().startswith(("rar://", "zip://")):
        return None
    return path[:6] + host + "/"


def library_roots(rpc, ready):
    """Get bounded pages. Stop on errors, rather than treating failure as empty."""
    seen = set()
    for method, key in LIBRARIES:
        start = 0
        while ready():
            response = json.loads(rpc(json.dumps({
                "jsonrpc": "2.0", "id": 1, "method": method,
                "params": {"properties": ["file"],
                           "limits": {"start": start, "end": start + PAGE_SIZE},
                           "sort": {"method": "file", "order": "ascending"}}
            })))
            result = response.get("result")
            if not isinstance(result, dict):
                raise RuntimeError("Library query failed")
            items = result.get(key, [])
            limits = result.get("limits", {})
            end, total = limits.get("end"), limits.get("total")
            if (not isinstance(items, list) or type(end) is not int or
                    type(total) is not int or end < start or end > total or
                    end - start != len(items)):
                raise RuntimeError("Invalid library page")
            for item in items:
                if not ready():
                    return
                root = archive_root(item.get("file"))
                if root and root not in seen:
                    seen.add(root)
                    yield root
            if end >= total:
                break
            if end <= start:
                raise RuntimeError("Library pagination stalled")
            start = end


def prewarm(rpc, listdir, ready, delay, max_archives=None, probe=None, skip_existing=False, progress=None, retry=None, skip_deferred=True, roots=None, unchanged=None, publish=None):
    """One directory call per unique RAR root; no media opens or library writes."""
    stats = {"attempted": 0, "listed": 0, "empty_or_failed": 0}
    if probe is not None:
        stats.update(dict.fromkeys(COUNTERS, 0))
    if skip_existing:
        if probe is None:
            raise ValueError("Skipping requires a cache probe")
        stats["skipped_existing"] = 0
    if retry is not None:
        stats["skipped_deferred"] = 0
    if unchanged is not None:
        stats["endpoint_unchanged"] = 0
        stats["endpoint_changed_or_unknown"] = 0
    for root in (library_roots(rpc, ready) if roots is None else roots):
        if not ready():
            break
        before = probe.snapshot(root) if probe is not None else None
        # Only skip optional prewarming. A matching RTI is not proof of fresh source volumes.
        if skip_existing and before[0] == "valid":
            stats["skipped_existing"] += 1
            if progress is not None:
                progress("skipped", dict(stats))
            continue
        if unchanged is not None and before[0] == "valid":
            if unchanged(root) is True:
                if publish is not None:
                    publish(root)
                stats["endpoint_unchanged"] += 1
                if progress is not None:
                    progress("skipped", dict(stats))
                continue
            stats["endpoint_changed_or_unknown"] += 1
        if (retry is not None and skip_deferred and
                (before is None or before[0] != "valid") and retry.deferred(root)):
            stats["skipped_deferred"] += 1
            if progress is not None:
                progress("skipped", dict(stats))
            continue
        if not ready():
            break
        if progress is not None:
            progress("starting", dict(stats))
        stats["attempted"] += 1
        listed = False
        try:
            folders, files = listdir(root)
            if folders or files:
                stats["listed"] += 1
                listed = True
            else:
                stats["empty_or_failed"] += 1
        except Exception:
            # Paths and exception messages may contain credentials.
            stats["empty_or_failed"] += 1
        if probe is not None:
            outcome = classify(before, probe.snapshot(root)) if listed else "unconfirmed"
            stats[outcome] += 1
            if publish is not None and outcome in ("created", "updated", "existing"):
                publish(root)
            if retry is not None:
                retry.observe(root, outcome if listed else "empty_or_failed")
        if progress is not None:
            progress("completed", dict(stats))
        if max_archives is not None and stats["attempted"] >= max_archives:
            break
        if not delay():
            break
    return stats
