# SPDX-License-Identifier: GPL-2.0-or-later
"""Opt-in prototype. Install on the isolated RAR Turbo instance only."""
import os
import time
import xbmc
import xbmcaddon
import xbmcgui
import xbmcvfs
from indexer import prewarm
from cacheprobe import CacheProbe
from retry import RetryJournal

addon = xbmcaddon.Addon()
monitor = xbmc.Monitor()
player = xbmc.Player()


def enabled():
    return addon.getSettingBool("enabled")


def ready():
    # A running VFS operation cannot be interrupted safely. Gate the next one.
    while not monitor.abortRequested() and enabled():
        if not player.isPlaying() and not xbmc.getCondVisibility("Library.IsScanningVideo"):
            return True
        if monitor.waitForAbort(5):
            return False
    return False


def delay():
    return not monitor.waitForAbort(2) and ready()


def idle():
    return not player.isPlaying() and not xbmc.getCondVisibility("Library.IsScanningVideo")


def test_finished(stats, limit=5):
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
        message = "Test stopped: library query failed. See Kodi log."
    else:
        stats.setdefault("skipped_deferred", 0)
        message = ("Test complete: {attempted}/{limit} archives attempted.\n"
                   "Existing skipped (not revalidated): {skipped_existing}.\n"
                   "Deferred retries skipped: {skipped_deferred}.\n"
                   "Listed: {listed}. Empty or failed: {empty_or_failed}.\n"
                   "New: {created}. Updated: {updated}. Existing: {existing}.\n"
                   "No matching record: {no_matching_record}. Unconfirmed: {unconfirmed}.\n"
                   "Time: {seconds:.1f} s (including waits).").format(limit=limit, **stats)
    if not stopped:
        message += "\nAutomatic reset failed; turn off preindexing manually."
    xbmcgui.Dialog().ok("RAR Turbo Preindex", message)
    # Fail closed within this service instance even if the setting write failed.
    while not stopped and enabled() and not monitor.abortRequested():
        if monitor.waitForAbort(5):
            return


def cache_probe():
    try:
        profile = xbmcaddon.Addon("vfs.rar").getAddonInfo("profile")
        if profile:
            local = xbmcvfs.translatePath(profile)
            if local:
                return CacheProbe(os.path.join(local, "rarturbo-index"))
    except Exception:
        pass
    return CacheProbe(None)


def retry_journal():
    try:
        profile = xbmcvfs.translatePath(addon.getAddonInfo("profile"))
        version = xbmcaddon.Addon("vfs.rar").getAddonInfo("version")
        if profile and version:
            return RetryJournal(os.path.join(profile, "retry-v1.json"), version)
    except Exception:
        pass
    return RetryJournal(None, "")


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
    def __init__(self, limit):
        self.limit = limit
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
        stats = prewarm(xbmc.executeJSONRPC, xbmcvfs.listdir, progress_ready, wait_between,
                        max_archives=limit, probe=cache_probe(), skip_existing=skip,
                        progress=progress.update if progress is not None else None,
                        retry=retry_journal(),
                        skip_deferred=addon.getSettingBool("skip_deferred"))
        stats.setdefault("skipped_existing", 0)
        stats.setdefault("skipped_deferred", 0)
        stats["seconds"] = time.monotonic() - started
        xbmc.log("RAR Turbo preindex: attempted={attempted} listed={listed} "
                 "empty_or_failed={empty_or_failed} created={created} updated={updated} "
                 "existing={existing} no_matching_record={no_matching_record} "
                 "unconfirmed={unconfirmed} skipped_existing={skipped_existing} skipped_deferred={skipped_deferred} seconds={seconds:.3f}".format(**stats), xbmc.LOGINFO)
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
        run_pass(limited)
        if limited:
            continue
        # Full-library mode alone revisits the library after six hours.
        for _ in range(360):
            if monitor.waitForAbort(60):
                return
            if not enabled():
                break


if __name__ == "__main__":
    main()
