# SPDX-License-Identifier: GPL-2.0-or-later
"""Kodi settings action: enqueue a command; never index on the script thread."""
import datetime
import os
import sys
sys.path.insert(0,os.path.join(os.path.dirname(__file__),"rarturbo_preindex"))
import xbmcaddon
import xbmcgui
import xbmcvfs
from control import PREFIX, STATE_FILE, read, pending, command, deadline
import time


def main():
    if len(sys.argv)!=3 or sys.argv[1] not in ("vfs.rar.turbo","vfs.rar"): return
    native=xbmcaddon.Addon(sys.argv[1])
    folder=xbmcvfs.translatePath(native.getAddonInfo("profile"))
    if not folder or not os.path.isabs(folder): return
    action=sys.argv[2]
    ui=xbmcgui.Dialog()
    if action in ("start","verify","cancel"):
        command(folder,action)
        ui.notification("RAR Turbo", "Stop requested" if action=="cancel" else
                        "Indexing requested. Starts when Kodi is idle.")
        return
    if action!="status": return
    state=read(folder,STATE_FILE)
    queued=pending(folder,state.get("last_command"))
    auto=native.getSettingBool(PREFIX+"automatic")
    hours=native.getSettingInt(PREFIX+"interval_hours")
    msg=["Status: "+state.get("phase","not run yet"),
         "Automatic indexing: "+("on" if auto else "off")]
    if queued: msg.append("Pending command: "+queued["action"])
    if state.get("result"): msg.append("Last result: "+state["result"])
    if auto:
        due=deadline(state,hours,time.time())
        msg.append("Next automatic due: "+datetime.datetime.fromtimestamp(due).strftime("%Y-%m-%d %H:%M"))
    c=state.get("counts") or {}
    if c:
        msg+=["Checked: %d / %d"%(c.get("checked",0),c.get("total",0)),
              "New: %d. Updated: %d. Attempted: %d."%(c.get("created",0),c.get("updated",0),c.get("attempted",0)),
              "Existing (not revalidated): %d. Endpoints checked: %d."%(c.get("existing_unchecked",0),c.get("endpoint_unchanged",0)),
              "Subtitle references: %d. Compressed: %d. Single-volume: %d. Tail CRC match: %d."%
              (c.get("subtitle_references",0),c.get("excluded_compressed",0),c.get("excluded_single_volume",0),c.get("excluded_stored_tail_crc_match",0)),
              "No index: %d. Empty/failed: %d. Unconfirmed: %d."%(c.get("no_matching_record",0),c.get("empty_or_failed",0),c.get("unconfirmed",0)),
              "Deferred: %d. Unknown: %d."%(c.get("deferred",0),c.get("unknown",0))]
    if state.get("publication"):
        p=state["publication"]
        msg.append("Shared: published=%d, identical=%d, not published=%d."%(p["published"],p["identical"],p["not_published"]))
    if state.get("seconds") is not None: msg.append("Last pass duration: %.1f s"%state["seconds"])
    ui.ok("RAR Turbo - Indexing status","\n".join(msg))


if __name__=="__main__":
    try: main()
    except Exception:
        xbmcgui.Dialog().notification("RAR Turbo","Indexing command failed")
