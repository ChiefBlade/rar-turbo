# SPDX-License-Identifier: GPL-2.0-or-later
"""Skin-independent XML dialog with live snapshot polling on the script thread."""
import time
import xbmc
import xbmcgui
from control import PREFIX, STATE_FILE, read, pending
from status_view import build_view, PAGES, ROWS
from ui_text import tr

XML="script-rarturbo-status.xml"
CLOSE,PREVIOUS,NEXT=20,21,22
TITLE,PHASE,TIMING,PROGRESS,FILL,SECTION,NOTE,PAGE=10,11,12,13,14,15,16,17
BAR_WIDTH=988


class LiveStatus(xbmcgui.WindowXMLDialog):
    def configure(self,native,folder,lang,detailed):
        self.native=native
        self.folder=folder
        self.lang=lang
        self.page=1 if detailed else 0
        self.closed=False
        self.initialized=False
        self.state={}
        self.labels={}
        self.last_percent=object()
        self.init_error=None

    def onInit(self):
        try:
            self.controls={i:self.getControl(i) for i in
                [TITLE,PHASE,TIMING,PROGRESS,FILL,SECTION,NOTE,PAGE,CLOSE,PREVIOUS,NEXT]+
                [100+i for i in range(ROWS)]+[200+i for i in range(ROWS)]}
            self.initialized=True
            self.controls[CLOSE].setLabel(tr(self.lang,"Close","Stäng"))
            self.controls[PREVIOUS].setLabel(tr(self.lang,"Previous","Föregående"))
            self.controls[NEXT].setLabel(tr(self.lang,"Next","Nästa"))
            self.setFocusId(CLOSE)
            self.refresh()
        except Exception as error:
            self.init_error=error
            self.finish()

    def label(self,i,value):
        if self.labels.get(i)!=value:
            self.controls[i].setLabel(value)
            self.labels[i]=value

    def refresh(self):
        if not self.initialized or self.closed: return
        state=read(self.folder,STATE_FILE)
        if state: self.state=state
        queued=pending(self.folder,self.state.get("last_command"))
        view=build_view(self.state,queued,self.native.getSettingBool(PREFIX+"automatic"),
                        self.native.getSettingInt(PREFIX+"interval_hours"),time.time(),self.lang,self.page)
        for i,k in ((TITLE,"title"),(PHASE,"phase"),(TIMING,"time"),(PROGRESS,"progress"),
                    (SECTION,"section"),(NOTE,"note")):
            self.label(i,view[k])
        self.label(PAGE,"%d / %d"%(self.page+1,PAGES))
        for i in range(ROWS):
            name,value=view["rows"][i] if i<len(view["rows"]) else (" "," ")
            self.label(100+i,name)
            self.label(200+i,value)
        pct=view["percent"]
        if pct!=self.last_percent:
            fill=self.controls[FILL]
            fill.setVisible(pct is not None and pct>0)
            if pct is not None and pct>0: fill.setWidth(max(1,BAR_WIDTH*pct//100))
            self.last_percent=pct

    def onClick(self,controlId):
        if controlId==CLOSE:
            self.finish()
        elif controlId in (PREVIOUS,NEXT):
            # Wrap between overview and the three detail pages.
            self.page=(self.page+(-1 if controlId==PREVIOUS else 1))%PAGES
            self.refresh()

    def onAction(self,action):
        # Kodi previous menu, navigation back, and mouse right-click.
        if action.getId() in (10,92,101):
            self.finish()

    def finish(self):
        if not self.closed:
            self.closed=True
            self.close()

    def live(self):
        monitor=xbmc.Monitor()
        try:
            self.show()
            began=time.monotonic()
            while not self.closed and not monitor.abortRequested():
                if self.initialized:
                    self.refresh()
                    interval=1.0
                else:
                    if time.monotonic()-began>5: raise RuntimeError("Status dialog not initialized")
                    interval=0.1
                # Monitor services Kodi's queued GUI callbacks while waiting.
                if monitor.waitForAbort(interval): break
            if self.init_error: raise self.init_error
        finally:
            self.finish()


def open_status(native,folder,lang,detailed):
    # WindowXMLDialog takes the add-on root, not the Python module directory.
    dialog=LiveStatus(XML,native.getAddonInfo("path"),"Default","720p")
    dialog.configure(native,folder,lang,detailed)
    try: dialog.live()
    finally: del dialog
