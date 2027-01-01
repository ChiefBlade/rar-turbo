# SPDX-License-Identifier: GPL-2.0-or-later
"""Run the actual scheduler with mock Kodi interfaces and deterministic stop."""
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"worker"))
import control

class Monitor:
    def __init__(self): self.stopped=False; self.on_wait=None
    def abortRequested(self): return self.stopped
    def waitForAbort(self,_):
        if self.on_wait: self.on_wait()
        else: self.stopped=True
        return self.stopped

class Native:
    def __init__(self,folder):
        self.folder=folder
        self.values={"rarturbo_enabled":True,"rarturbo_preindex_automatic":False,
                     "rarturbo_preindex_interval_hours":24,"rarturbo_preindex_idle_delay":15,
                     "rarturbo_preindex_publish_shared":False,"rarturbo_preindex_show_progress":False}
    def getAddonInfo(self,k): return {"id":"vfs.rar.turbo","profile":self.folder,"version":"22.0.5.19"}[k]
    def getSettingBool(self,k): return self.values.get(k,False)
    def getSettingInt(self,k): return self.values[k]
    def getSettingString(self,k): return ""

player=SimpleNamespace(isPlaying=lambda:False)
visibility={"System.AddonIsEnabled(vfs.rar.turbo)":True}
xbmc=SimpleNamespace(Monitor=Monitor,Player=lambda:player,
    getGlobalIdleTime=lambda:60,getCondVisibility=lambda key:visibility.get(key,False),
    log=lambda *a:None, LOGINFO=0, LOGWARNING=1,executeJSONRPC=lambda _:None)
sys.modules["xbmc"]=xbmc
sys.modules["xbmcaddon"]=SimpleNamespace()
sys.modules["xbmcgui"]=SimpleNamespace(Dialog=lambda:SimpleNamespace(notification=lambda *a:None))
sys.modules["xbmcvfs"]=SimpleNamespace(translatePath=lambda p:p)
import service

def fake_discover(rpc,ready):
    assert ready()
    return {}

def fake_run(roots,probe,vfs,ready,wait,retry,exclusions,publisher,verify,progress):
    assert ready()
    return {"total":0,"checked":0,"attempted":0,"created":0,"updated":0},True

service.discover=fake_discover
service.run=fake_run

def test_manual_off():
    with tempfile.TemporaryDirectory() as td:
        native=Native(td); c=control.command(td,"start")
        sched=service.Scheduler(native); sched.main()
        state=control.read(td,control.STATE_FILE)
        assert state["result"]=="complete" and state["trigger"]=="manual"
        assert state["mode"]=="incremental" and state["last_command"]==c["id"]
        assert not native.getSettingBool("rarturbo_preindex_automatic")
        # No rerun after Kodi restart: command already acknowledged.
        sched2=service.Scheduler(native); sched2.main()
        assert control.read(td,control.STATE_FILE)["finished"]==state["finished"]

def test_auto_and_verify():
    with tempfile.TemporaryDirectory() as td:
        native=Native(td); native.values["rarturbo_preindex_automatic"]=True
        sched=service.Scheduler(native); sched.main()
        state=control.read(td,control.STATE_FILE)
        assert state["trigger"]=="automatic" and state["result"]=="complete"
        sched=service.Scheduler(native); sched.main()
        assert control.read(td,control.STATE_FILE)["finished"]==state["finished"]
        control.command(td,"verify")
        sched=service.Scheduler(native); sched.main()
        assert control.read(td,control.STATE_FILE)["mode"]=="verify"
    with tempfile.TemporaryDirectory() as td:
        native=Native(td); native.values.update(rarturbo_preindex_automatic=True,rarturbo_preindex_verify_automatic=True)
        service.Scheduler(native).main()
        assert control.read(td,control.STATE_FILE)["mode"]=="verify"

def test_cancel_pause_conflict():
    with tempfile.TemporaryDirectory() as td:
        native=Native(td); sched=service.Scheduler(native)
        sched.mode="incremental"; sched.job_type="manual"
        player.isPlaying=lambda:True
        def resume(): player.isPlaying=lambda:False
        sched.monitor.on_wait=resume
        assert sched.ready()
        player.isPlaying=lambda:True
        sched.monitor.on_wait=lambda:control.command(td,"cancel")
        assert not sched.ready() and sched.stop_reason=="canceled"
        player.isPlaying=lambda:False
        visibility["System.AddonIsEnabled(vfs.rar)"]=True
        assert not sched.allowed()
        visibility["System.AddonIsEnabled(vfs.rar)"]=False
        visibility["System.AddonIsEnabled(service.rarturbo.preindex)"]=True
        assert not sched.allowed()
        visibility["System.AddonIsEnabled(service.rarturbo.preindex)"]=False
    with tempfile.TemporaryDirectory() as td:
        native=Native(td); control.command(td,"start")
        with control.run_lock(td):
            sched=service.Scheduler(native); sched.main()
            assert control.read(td,control.STATE_FILE)["phase"]=="waiting for audit"
        sched=service.Scheduler(native); sched.main()
        assert control.read(td,control.STATE_FILE)["result"]=="complete"

test_manual_off()
test_auto_and_verify()
test_cancel_pause_conflict()
print("Kodi scheduler simulation: manual while off, interval, verify, pause, cancel, provider and Audit lock passed")
