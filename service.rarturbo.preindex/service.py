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


def test_finished(stats):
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
        message = ("Test complete: {attempted}/5 archives attempted.\n"
                   "Existing skipped (not revalidated): {skipped_existing}.\n"
                   "Listed: {listed}. Empty or failed: {empty_or_failed}.\n"
                   "New: {created}. Updated: {updated}. Existing: {existing}.\n"
                   "No matching record: {no_matching_record}. Unconfirmed: {unconfirmed}.\n"
                   "Time: {seconds:.1f} s (including waits).").format(**stats)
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


def run_pass(limited):
    try:
        started = time.monotonic()
        # Skip only in limited mode. Periodic full passes still visit every root.
        skip = limited and addon.getSettingBool("skip_existing")
        stats = prewarm(xbmc.executeJSONRPC, xbmcvfs.listdir, ready, delay,
                        max_archives=5 if limited else None, probe=cache_probe(),
                        skip_existing=skip)
        stats.setdefault("skipped_existing", 0)
        stats["seconds"] = time.monotonic() - started
        xbmc.log("RAR Turbo preindex: attempted={attempted} listed={listed} "
                 "empty_or_failed={empty_or_failed} created={created} updated={updated} "
                 "existing={existing} no_matching_record={no_matching_record} "
                 "unconfirmed={unconfirmed} skipped_existing={skipped_existing} seconds={seconds:.3f}".format(**stats), xbmc.LOGINFO)
    except Exception:
        stats = None
        xbmc.log("RAR Turbo preindex: pass failed", xbmc.LOGWARNING)
    if limited:
        test_finished(stats)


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
