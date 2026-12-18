# SPDX-License-Identifier: GPL-2.0-or-later
"""Opt-in prototype. Install on the isolated RAR Turbo instance only."""
import os
import time
import xbmc
import xbmcaddon
import xbmcgui
import xbmcvfs
from indexer import prewarm, library_roots
from cacheprobe import CacheProbe
from retry import RetryJournal
from incremental import endpoint_match, status
from publisher import Publisher

addon = xbmcaddon.Addon()
monitor = xbmc.Monitor()
player = xbmc.Player()


def enabled():
    return addon.getSettingBool("enabled")


def ready():
    # A running VFS operation cannot be interrupted safely. Gate the next one.
    while not monitor.abortRequested() and enabled():
        if not player.isPlaying() and not xbmc.getCondVisibility("Library.IsScanningVideo"):
            seconds = idle_delay()
            if not seconds or xbmc.getGlobalIdleTime() >= seconds:
                return True
        if monitor.waitForAbort(5):
            return False
    return False


def delay():
    return not monitor.waitForAbort(2) and ready()


def idle():
    return not player.isPlaying() and not xbmc.getCondVisibility("Library.IsScanningVideo")


def test_finished(stats, limit=5, reason=None):
    """Stop the one-shot test before displaying its result."""
    if monitor.abortRequested() or not enabled():
        return
    try:
        stopped = bool(addon.setSettingBool("enabled", False))
    except Exception:
        stopped = False
    if not stopped:
        xbmc.log("RAR Turbo preindex: could not reset enable setting", xbmc.LOGWARNING)
    # Do not pop a modal dialog over playback or a library scan.
    while not monitor.abortRequested() and not idle():
        if monitor.waitForAbort(5):
            return
    if monitor.abortRequested():
        return
    if stats is None:
        message = reason or "Test stopped: library query failed. See Kodi log."
    else:
        stats.setdefault("skipped_deferred", 0)
        message = ("Test complete: {attempted}/{limit} archives attempted.\n"
                   "Existing skipped (not revalidated): {skipped_existing}.\n"
                   "Deferred retries skipped: {skipped_deferred}.\n"
                   "Listed: {listed}. Empty or failed: {empty_or_failed}.\n"
                   "New: {created}. Updated: {updated}. Existing: {existing}.\n"
                   "No matching record: {no_matching_record}. Unconfirmed: {unconfirmed}.\n"
                   "Time: {seconds:.1f} s (including waits).").format(limit=limit, **stats)
    if stats is not None and "publication" in stats:
        message += "\n" + stats["publication"]
    if stats is not None and "library" in stats:
        message += "\n\n" + status_text(stats["library"])
    if not stopped:
        message += "\nAutomatic reset failed; turn off preindexing manually."
    xbmcgui.Dialog().ok("RAR Turbo Preindex", message)
    # Fail closed within this service instance even if the setting write failed.
    while not stopped and enabled() and not monitor.abortRequested():
        if monitor.waitForAbort(5):
            return


def provider():
    # Kodi Piers Addon(id) only resolves enabled add-ons.
    found = {}
    for key in ("vfs.rar", "vfs.rar.turbo"):
        if not xbmc.getCondVisibility(f"System.AddonIsEnabled({key})"):
            continue
        try:
            found[key] = xbmcaddon.Addon(key)
        except RuntimeError:
            continue
    if len(found) != 1:
        raise ValueError("Enable exactly one RAR provider and restart Kodi.")
    key, native = found.popitem()
    if key == "vfs.rar.turbo" and not native.getSettingBool("rarturbo_enabled"):
        raise ValueError("Enable RAR Turbo in the VFS settings and restart Kodi.")
    # Older integrated builds have no toggle. The ID alone cannot distinguish
    # these from stock vfs.rar, so use only on a known Turbo installation.
    return key, native


def cache_probe(native):
    try:
        profile = native.getAddonInfo("profile")
        if profile:
            local = xbmcvfs.translatePath(profile)
            if local:
                return CacheProbe(os.path.join(local, "rarturbo-index"))
    except Exception:
        pass
    return CacheProbe(None)


def retry_journal(key, native):
    try:
        profile = xbmcvfs.translatePath(addon.getAddonInfo("profile"))
        version = native.getAddonInfo("version")
        if profile and version:
            filename = "retry-v1.json" if key == "vfs.rar" else "retry-turbo-v1.json"
            return RetryJournal(os.path.join(profile, filename), version)
    except Exception:
        pass
    return RetryJournal(None, "")


def status_text(counts):
    return ("Library records (not live validation): {indexed}/{total}. "
            "Pending: {pending}. Deferred: {deferred}. Unknown: {unknown}.").format(**counts)


def idle_delay():
    try:
        seconds = addon.getSettingInt("idle_delay")
        if type(seconds) is int and 0 <= seconds <= 120:
            return seconds
    except Exception:
        pass
    return 0


def wait_start():
    seconds = idle_delay()
    while ready():
        if not seconds or xbmc.getGlobalIdleTime() >= seconds:
            return True
        if monitor.waitForAbort(2):
            break
    return False


def test_limit():
    """Only allow bounded, known test sizes; invalid settings fall back to five."""
    try:
        value = addon.getSettingInt("test_limit")
        if type(value) is int and 5 <= value <= 100 and value % 5 == 0:
            return value
    except Exception:
        pass
    return 5


class TestProgress:
    """Optional nonmodal progress, closed on pause/abort/error."""
    def __init__(self, limit, full=False):
        self.limit = max(1, limit)
        self.full = full
        self.dialog = None
        self.broken = False
        self.last = None

    def close(self):
        dialog, self.dialog = self.dialog, None
        if dialog is not None:
            try:
                dialog.close()
            except Exception:
                self.broken = True

    def gate(self):
        if not idle():
            self.close()
        return ready()

    def update(self, phase, stats):
        if self.broken or monitor.abortRequested() or not enabled() or not idle():
            self.close()
            return
        done = stats["attempted"]
        skipped = stats.get("skipped_existing", 0)
        # Throttle rapid skipped-record updates, never throttle actual attempts.
        now = time.monotonic()
        if phase == "skipped" and self.dialog is not None and self.last is not None and now - self.last < 0.3:
            return
        message = f"Done {done}/{self.limit} | Skipped {skipped} | New {stats.get('created', 0)}"
        if phase == "starting":
            message = f"Archive {done + 1}/{self.limit} | Skipped {skipped} | New {stats.get('created', 0)}"
        if stats.get("skipped_deferred", 0) and phase != "discovery":
            message += f" | Deferred {stats['skipped_deferred']}"
        if self.full:
            done = (stats["attempted"] + stats.get("skipped_existing", 0) +
                    stats.get("skipped_deferred", 0) + stats.get("endpoint_unchanged", 0))
            message = f"Library {done}/{self.limit} checked | New {stats.get('created', 0)}"
        if phase == "counting":
            message = "Calculating library totals..."
        if phase == "discovery":
            message = "Finding RAR archives..."
        try:
            if self.dialog is None:
                self.dialog = xbmcgui.DialogProgressBG()
                self.dialog.create("RAR Turbo Preindex", message)
            self.dialog.update(min(100, done * 100 // self.limit),
                               "RAR Turbo Preindex", message)
            self.last = now
        except Exception:
            self.broken = True
            self.close()


def run_pass(limited):
    limit = test_limit() if limited else None
    progress = None
    if limited:
        try:
            if addon.getSettingBool("show_progress"):
                progress = TestProgress(limit)
        except Exception:
            pass
    try:
        started = time.monotonic()
        # Skip only in limited mode. Periodic full passes still visit every root.
        skip = limited and addon.getSettingBool("skip_existing")
        if progress is not None:
            progress.update("discovery", {"attempted": 0})
        progress_ready = progress.gate if progress is not None else ready
        def wait_between():
            if progress is not None:
                if not idle():
                    progress.close()
                return not monitor.waitForAbort(2) and progress_ready()
            return delay()
        try:
            key, native = provider()
        except ValueError as error:
            xbmc.log("RAR Turbo preindex: " + str(error), xbmc.LOGWARNING)
            if progress is not None:
                progress.close()
            if limited:
                test_finished(None, limit, str(error))
            return
        probe = cache_probe(native)
        publish = None
        if addon.getSettingBool("publish_shared"):
            try:
                def active():
                    return (enabled() and addon.getSettingBool("publish_shared") and
                            not monitor.abortRequested() and idle())
                publish = Publisher(probe, addon.getSettingString("publish_media"),
                                    addon.getSettingString("publish_folder"), xbmcvfs.Stat, active)
            except Exception:
                xbmc.log("RAR Turbo preindex: check publisher mapping and local output folder", xbmc.LOGWARNING)
        retry = retry_journal(key, native)
        rpc_time = 0.0
        pages = 0
        first = None
        def query(request):
            nonlocal rpc_time, pages
            begin = time.monotonic()
            result = xbmc.executeJSONRPC(request)
            rpc_time += time.monotonic() - begin
            pages += 1
            return result
        def list_archive(root):
            nonlocal first
            if first is None:
                first = time.monotonic() - started
            return xbmcvfs.listdir(root)
        # Only consume as many pages as required to reach the test limit.
        # Retain exact library counts on request by finishing discovery later.
        discovered = []
        def stream():
            for root in library_roots(query, progress_ready):
                discovered.append(root)
                yield root
        roots = stream() if limited else list(library_roots(query, progress_ready))
        if not progress_ready():
            return
        if not limited and addon.getSettingBool("show_progress"):
            progress = TestProgress(len(roots), full=True)
            progress_ready = progress.gate
            progress.update("discovery", {"attempted": 0})
        stats = prewarm(query, list_archive, progress_ready, wait_between,
                        max_archives=limit, probe=probe, skip_existing=skip,
                        progress=progress.update if progress is not None else None,
                        retry=retry,
                        skip_deferred=addon.getSettingBool("skip_deferred"),
                        roots=roots, publish=publish,
                        unchanged=(lambda root: endpoint_match(probe, root, xbmcvfs.Stat, progress_ready))
                        if not limited else None)
        if publish is not None:
            stats["publication"] = ("Shared: published={published} identical={identical} "
                                    "not_published={not_published}").format(**publish.counts)
            xbmc.log("RAR Turbo preindex: " + stats["publication"], xbmc.LOGINFO)
        elif addon.getSettingBool("publish_shared"):
            stats["publication"] = "Sharing inactive. Check media root and local folder."
        stats.setdefault("skipped_existing", 0)
        stats.setdefault("skipped_deferred", 0)
        if not limited or addon.getSettingBool("test_total"):
            if limited:
                if progress is not None:
                    progress.update("counting", stats)
                for _ in roots:
                    pass
                roots = discovered
            if not progress_ready():
                return
            stats["library"] = status(roots, probe, retry, progress_ready)
        xbmc.log(f"RAR Turbo preindex: pages={pages} rpc_seconds={rpc_time:.3f} "
                 f"first_listing_seconds={first if first is not None else -1:.3f}",
                 xbmc.LOGINFO)
        stats.setdefault("endpoint_unchanged", 0)
        stats.setdefault("endpoint_changed_or_unknown", 0)
        stats["seconds"] = time.monotonic() - started
        xbmc.log("RAR Turbo preindex: attempted={attempted} listed={listed} "
                 "empty_or_failed={empty_or_failed} created={created} updated={updated} "
                 "existing={existing} no_matching_record={no_matching_record} "
                 "unconfirmed={unconfirmed} skipped_existing={skipped_existing} skipped_deferred={skipped_deferred} seconds={seconds:.3f}".format(**stats), xbmc.LOGINFO)
        if "library" in stats:
            xbmc.log("RAR Turbo preindex: library " + status_text(stats["library"]) +
                 " endpoint_unchanged={endpoint_unchanged} endpoint_changed_or_unknown={endpoint_changed_or_unknown}".format(**stats),
                 xbmc.LOGINFO)
        if not limited and enabled() and idle() and addon.getSettingBool("show_progress"):
            try:
                xbmcgui.Dialog().notification("RAR Turbo Preindex", status_text(stats["library"]))
            except Exception:
                pass
    except Exception:
        stats = None
        xbmc.log("RAR Turbo preindex: pass failed", xbmc.LOGWARNING)
    finally:
        if progress is not None:
            progress.close()
    if limited:
        test_finished(stats, limit)


def main():
    while not monitor.abortRequested():
        if not enabled():
            if monitor.waitForAbort(10):
                return
            continue
        limited = not addon.getSettingBool("full_library")
        if not wait_start():
            continue
        run_pass(limited)
        if limited:
            continue
        # Full-library mode revisits library and endpoint metadata every 30 minutes.
        for _ in range(30):
            if monitor.waitForAbort(60):
                return
            if not enabled() or not addon.getSettingBool("full_library"):
                break


if __name__ == "__main__":
    main()
