# SPDX-License-Identifier: GPL-2.0-or-later
"""Opt-in prototype. Install on the isolated RAR Turbo instance only."""
import xbmc
import xbmcaddon
import xbmcvfs
from indexer import prewarm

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


def main():
    while not monitor.abortRequested():
        if not enabled():
            if monitor.waitForAbort(10):
                return
            continue
        try:
            stats = prewarm(xbmc.executeJSONRPC, xbmcvfs.listdir, ready, delay,
                            max_archives=None if addon.getSettingBool("full_library") else 5)
            xbmc.log("RAR Turbo preindex: attempted={attempted} listed={listed} "
                     "empty_or_failed={empty_or_failed}".format(**stats), xbmc.LOGINFO)
        except Exception:
            xbmc.log("RAR Turbo preindex: pass failed", xbmc.LOGWARNING)
        # Revisit the library periodically; do not loop tightly on failures.
        for _ in range(360):
            if monitor.waitForAbort(60):
                return
            if not enabled():
                break


if __name__ == "__main__":
    main()
