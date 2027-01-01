# SPDX-License-Identifier: GPL-2.0-or-later
"""Kodi settings actions: request a pass or show read-only information."""
import os
import sys
import time
from pathlib import Path
sys.path.insert(0,os.path.join(os.path.dirname(__file__),"rarturbo_preindex"))
import xbmc
import xbmcaddon
import xbmcgui
import xbmcvfs
from control import PREFIX, STATE_FILE, read, pending, command
from ui_text import language,tr
from status_view import render

GUIDE=(
    ("quickstart","Quick start","Kom igång"),
    ("server","Server publishing shared indexes","Server som publicerar delade index"),
    ("clients","Clients using shared indexes","Klienter som använder delade index"),
    ("indexing","Indexing and scheduling","Indexering och schemaläggning"),
    ("statistics","Statistics and archive types","Statistik och arkivtyper"),
    ("troubleshooting","Troubleshooting and settings","Felsökning och inställningar"),
)


def article(ui,lang,key,heading):
    base=Path(__file__).resolve().parent/"resources"/"help"
    target=base/lang/(key+".txt")
    if not target.is_file(): target=base/"en"/(key+".txt")
    ui.textviewer(heading,target.read_text(encoding="utf-8"))


def main():
    if len(sys.argv)!=3 or sys.argv[1] not in ("vfs.rar.turbo","vfs.rar"): return
    native=xbmcaddon.Addon(sys.argv[1])
    action=sys.argv[2]
    ui=xbmcgui.Dialog()
    lang=language(xbmc)
    def t(en,sv): return tr(lang,en,sv)
    if action=="help":
        while True:
            choices=[t(en,sv) for _,en,sv in GUIDE]
            select=ui.select(t("RAR Turbo - User guide","RAR Turbo - Användarguide"),choices)
            if not 0<=select<len(GUIDE): return
            article(ui,lang,GUIDE[select][0],choices[select])
    if action in ("credits","changelog"):
        title=t("Credits and version","Credits och version") if action=="credits" else t("What's new","Nyheter")
        article(ui,lang,action,"RAR Turbo - "+title+" ("+native.getAddonInfo("version")+")")
        return
    folder=xbmcvfs.translatePath(native.getAddonInfo("profile"))
    if not folder or not os.path.isabs(folder): return
    if action in ("start","verify","cancel"):
        command(folder,action)
        ui.notification("RAR Turbo", t("Stop requested","Avbrott begärt") if action=="cancel" else
                        t("Indexing requested. Starts when playback and scans are inactive.",
                          "Indexering begärd. Startar när uppspelning och skanning inte pågår."))
        return
    if action not in ("status","details"): return
    try:
        from status_dialog import open_status
        open_status(native,folder,lang,action=="details")
    except Exception as error:
        # A failed skin/control load must not prevent seeing the last result.
        xbmc.log("RAR Turbo live status: "+type(error).__name__,xbmc.LOGWARNING)
        state=read(folder,STATE_FILE)
        queued=pending(folder,state.get("last_command"))
        auto=native.getSettingBool(PREFIX+"automatic")
        hours=native.getSettingInt(PREFIX+"interval_hours")
        ui.notification("RAR Turbo",t("Live status unavailable; showing snapshot.","Realtidsstatus inte tillgänglig; visar ögonblicksbild."))
        ui.textviewer(t("RAR Turbo - Status snapshot","RAR Turbo - Statusögonblicksbild"),
                      render(state,queued,auto,hours,time.time(),lang,action=="details"))



if __name__=="__main__":
    try: main()
    except Exception:
        xbmcgui.Dialog().notification("RAR Turbo",tr(language(xbmc),"Indexing command failed","Indexeringskommandot misslyckades"))
