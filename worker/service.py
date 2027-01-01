# SPDX-License-Identifier: GPL-2.0-or-later
"""One native addon service, opt-in automatic scheduler and manual queue."""
import json
import os
import time
import xbmc
import xbmcaddon
import xbmcgui
import xbmcvfs
from cacheprobe import CacheProbe
from control import (PREFIX, STATE_FILE, read, write, pending, deadline, interval,
                     run_lock, engine_version)
from engine import discover, run
from exclusions import read_exclusions, save_exclusions
from publisher import Publisher
from retry import RetryJournal
from ui_text import language,tr,result_label


class Scheduler:
    def __init__(self,native):
        self.native=native
        self.lang=language(xbmc)
        self.id=native.getAddonInfo("id")
        self.version=native.getAddonInfo("version")
        self.folder=xbmcvfs.translatePath(native.getAddonInfo("profile"))
        if not self.folder or not os.path.isabs(self.folder): raise ValueError("Invalid profile")
        os.makedirs(self.folder,exist_ok=True)
        self.monitor=xbmc.Monitor()
        self.player=xbmc.Player()
        self.state=read(self.folder,STATE_FILE)
        self.state.setdefault("last_command","")
        # A previous active pass was interrupted by closing Kodi or a crash.
        if self.state.get("phase") in ("running","paused","discovering"):
            self.state.update(phase="idle",result="interrupted",finished=time.time())
            self.persist()
        self.dialog=None
        self.last_ui=0
        self.last_save=0
        self.stop_reason=None
        self.mode=None
        self.job_type=None
        self.publish_config=None
        self.publisher=None
        self.work_phase="running"
        self.progress_error_logged=False

    def flag(self,key):
        return self.native.getSettingBool(PREFIX+key)

    def number(self,key):
        return self.native.getSettingInt(PREFIX+key)

    def allowed(self):
        try:
            if self.id not in ("vfs.rar","vfs.rar.turbo"): return False
            other="vfs.rar" if self.id=="vfs.rar.turbo" else "vfs.rar.turbo"
            return (self.native.getSettingBool("rarturbo_enabled") and
                    xbmc.getCondVisibility(f"System.AddonIsEnabled({self.id})") and
                    not xbmc.getCondVisibility(f"System.AddonIsEnabled({other})") and
                    not xbmc.getCondVisibility("System.AddonIsEnabled(service.rarturbo.preindex)"))
        except Exception: return False

    def auto(self):
        try: return self.flag("automatic")
        except Exception: return False

    def not_busy(self):
        # Playback and library scans gate all media work. Pointer movement,
        # settings dialogs and menu navigation must not pause an active pass.
        try:
            return (not self.player.isPlaying() and
                    not xbmc.getCondVisibility("Library.IsScanningVideo"))
        except Exception: return False

    def can_start(self,manual):
        if not self.not_busy(): return False
        if manual: return True
        try:
            wait=max(0,min(120,self.number("idle_delay")))
            return xbmc.getGlobalIdleTime()>=wait
        except Exception: return False

    def persist(self):
        write(self.folder,STATE_FILE,self.state)
        self.last_save=time.monotonic()

    def close_progress(self):
        if self.dialog is not None:
            try: self.dialog.close()
            except Exception: pass
            self.dialog=None

    def set_phase(self,phase):
        if self.state.get("phase")!=phase:
            self.state["phase"]=phase
            self.persist()

    def notice_request(self):
        request=pending(self.folder,self.state.get("last_command"))
        if request and request["action"]=="cancel":
            self.state["last_command"]=request["id"]
            self.stop_reason="canceled"
            self.persist()
        elif request and (request["action"]=="start" or self.mode=="verify"):
            # Start while a pass is already in progress is satisfied by it;
            # verify during an incremental pass remains queued for later.
            self.state["last_command"]=request["id"]
            self.persist()

    def active(self):
        if self.monitor.abortRequested():
            self.stop_reason="interrupted"
            return False
        self.notice_request()
        if self.stop_reason: return False
        if not self.allowed() or (self.job_type=="automatic" and not self.auto()):
            self.stop_reason="canceled"
            return False
        return True

    def ready(self):
        while self.active():
            if self.not_busy():
                changed=self.state.get("phase")!=self.work_phase
                self.set_phase(self.work_phase)
                self.refresh_indicator(force=changed)
                return True
            self.close_progress()
            self.set_phase("paused")
            if self.monitor.waitForAbort(2): break
        if not self.stop_reason: self.stop_reason="interrupted"
        return False

    def wait_between(self):
        # Cooperative pause between actual archive listings, not every skip.
        return not self.monitor.waitForAbort(0.1) and self.ready()

    def config(self):
        return (self.flag("publish_shared"),
                self.native.getSettingString(PREFIX+"publish_media"),
                self.native.getSettingString(PREFIX+"publish_folder"))

    def publisher_active(self):
        # Do not publish under an outdated configuration or while Kodi is busy.
        return self.active() and self.not_busy() and self.config()==self.publish_config

    def refresh_indicator(self,force=False):
        now=time.monotonic()
        if not force and now-self.last_ui<0.7: return
        self.last_ui=now
        if not self.flag("show_progress") or not self.not_busy():
            self.close_progress()
            return
        try:
            if self.work_phase=="discovering":
                info=self.state.get("discovery") or {}
                message=tr(self.lang,"Reading library | Archives found: {0}","Läser bibliotek | Hittade arkiv: {0}").format(info.get("archives",0))
                percent=0  # Total not yet known; do not invent a percentage.
            else:
                stats=self.state.get("counts") or {}
                total=stats.get("total",0)
                checked=stats.get("checked",0)
                percent=min(100,100*checked//total) if total else 0
                message=tr(self.lang,"Library {0}/{1} | New {2} | Updated {3}","Bibliotek {0}/{1} | Nya {2} | Uppdaterade {3}").format(checked,total,stats.get("created",0),stats.get("updated",0))
            if self.dialog is None:
                self.dialog=xbmcgui.DialogProgressBG()
                self.dialog.create("RAR Turbo",message)
            self.dialog.update(percent,"RAR Turbo",message)
        except Exception as error:
            self.close_progress()
            if not self.progress_error_logged:
                xbmc.log("RAR Turbo progress indicator: "+type(error).__name__,xbmc.LOGWARNING)
                self.progress_error_logged=True

    def publish_progress(self):
        if self.publisher is not None:
            self.state["publication"]=dict(self.publisher.counts)

    def report_discovery(self,stats):
        self.state["discovery"]=dict(stats)
        if time.monotonic()-self.last_save>=1: self.persist()
        self.refresh_indicator()

    def progress(self,stats):
        self.state["counts"]=dict(stats)
        self.publish_progress()
        if time.monotonic()-self.last_save>=1: self.persist()
        self.refresh_indicator()

    def pass_once(self,request):
        self.job_type="manual" if request else "automatic"
        self.mode="verify" if (request and request["action"]=="verify") or (not request and self.flag("verify_automatic")) else "incremental"
        self.stop_reason=None
        if request: self.state["last_command"]=request["id"]
        self.work_phase="discovering"
        self.publisher=None
        self.progress_error_logged=False
        # The old result is not the result of this run.
        self.state.update(phase="discovering",mode=self.mode,trigger=self.job_type,started=time.time(),counts={},
                          result=None,discovery={},publication=None)
        self.persist()
        start=time.monotonic()
        pub=None
        probe=CacheProbe(os.path.join(self.folder,"rarturbo-index"))
        # A fresh Kodi profile may not yet have a local index folder. The VFS
        # creates it; FileNotFoundError is handled as missing.
        retry=RetryJournal(os.path.join(self.folder,"retry-turbo-v1.json" if self.id=="vfs.rar.turbo" else "retry-v1.json"),
                           engine_version(self.version))
        exclusions=read_exclusions(self.folder,self.version)
        status="failed"
        try:
            self.refresh_indicator(force=True)
            self.publish_config=self.config()
            if self.publish_config[0]:
                pub=Publisher(probe,self.publish_config[1],self.publish_config[2],xbmcvfs.Stat,self.publisher_active)
            self.publisher=pub
            self.publish_progress()
            roots=discover(xbmc.executeJSONRPC,self.ready,self.report_discovery)
            self.work_phase="running"
            self.state["counts"]={"total":len(roots),"checked":0,"created":0,"updated":0,"attempted":0}
            if not self.ready(): raise InterruptedError()
            self.persist()
            self.refresh_indicator(force=True)
            counts,complete=run(roots,probe,xbmcvfs,self.ready,self.wait_between,retry,exclusions,pub,
                                self.mode=="verify",self.progress)
            self.state["counts"]=counts
            status="complete" if complete else self.stop_reason or "interrupted"
        except InterruptedError:
            status=self.stop_reason or "interrupted"
        except Exception as error:
            # Never log exception strings containing SMB paths or credentials.
            xbmc.log("RAR Turbo preindex: "+type(error).__name__,xbmc.LOGWARNING)
            status=self.stop_reason or "failed"
        finally:
            # Keep the indicator through saving the completed classifications.
            try: save_exclusions(self.folder,self.version,exclusions)
            except Exception:
                xbmc.log("RAR Turbo preindex: could not save classifications",xbmc.LOGWARNING)
                if status=="complete": status="failed"
            self.state.update(phase="idle",result=status,finished=time.time(),seconds=round(time.monotonic()-start,3),
                              publication=dict(pub.counts) if pub else None)
            try: self.persist()
            finally:
                self.close_progress()
                self.publisher=None
            xbmc.log("RAR Turbo preindex: "+json.dumps({k:self.state[k] for k in
                ("mode","trigger","result","counts","publication","seconds")},separators=(",",":")),xbmc.LOGINFO)
            if self.job_type=="manual" and not self.monitor.abortRequested():
                try: xbmcgui.Dialog().notification("RAR Turbo",result_label(self.lang,status)+". "+tr(self.lang,"Open Indexing status for details.","Öppna Indexeringsstatus för detaljer."))
                except Exception: pass

    def main(self):
        xbmc.log("RAR Turbo scheduled preindex: service ready",xbmc.LOGINFO)
        while not self.monitor.abortRequested():
            try:
                request=pending(self.folder,self.state.get("last_command"))
                if request and request["action"]=="cancel":
                    self.state.update(last_command=request["id"],phase="idle",result="canceled",finished=time.time())
                    self.persist()
                    request=None
                now=time.time()
                due=self.auto() and now>=deadline(self.state,self.number("interval_hours"),now)
                if (request or due) and self.allowed():
                    if self.can_start(request is not None):
                        try:
                            with run_lock(self.folder):
                                # Re-read request after acquiring the Audit lock.
                                latest=pending(self.folder,self.state.get("last_command"))
                                if latest and latest["action"]=="cancel": continue
                                now=time.time()
                                if (self.allowed() and self.can_start(latest is not None) and
                                        (latest or (self.auto() and now>=deadline(self.state,self.number("interval_hours"),now)))):
                                    self.pass_once(latest)
                        except OSError:
                            self.set_phase("waiting for audit")
                    else:
                        self.set_phase("queued")
                elif request:
                    self.set_phase("blocked: RAR provider")
                elif self.state.get("phase")!="idle":
                    self.set_phase("idle")
            except Exception as error:
                xbmc.log("RAR Turbo scheduler: "+type(error).__name__,xbmc.LOGWARNING)
                if self.monitor.waitForAbort(15): return
            if self.monitor.waitForAbort(2): return


def main():
    Scheduler(xbmcaddon.Addon()).main()


if __name__=="__main__":
    main()
