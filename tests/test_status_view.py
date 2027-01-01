# SPDX-License-Identifier: GPL-2.0-or-later
"""Live status: installed layout, polling, navigation and read-only actions."""
from pathlib import Path
from types import SimpleNamespace
import sys
import tempfile
import runpy
import shutil
import xml.etree.ElementTree as ET
worker=Path(__file__).resolve().parents[1]/"worker"
sys.path.insert(0,str(worker))
import control
from status_view import build_view,render,PAGES,ROWS
from ui_text import language

counts=dict(total=10449,checked=10449,created=0,updated=0,attempted=0,
            existing_unchecked=10362,subtitle_references=48,excluded_compressed=36,
            excluded_single_volume=1,excluded_stored_tail_crc_match=1,deferred=1,unknown=0)
state=dict(phase="idle",result="complete",counts=counts,mode="incremental",trigger="manual",
           finished=100,seconds=63.5,publication=dict(published=0,identical=0,not_published=0))
for lang in ("en","sv"):
    summary=render(state,None,False,24,200,lang)
    detail=render(state,None,False,24,200,lang,True)
    assert len(summary)<len(detail)
    for value in ("10449 / 10449","10362","3.5 s","100%"): assert value in summary
    for value in ("48","36","CRC"): assert value in detail
    assert ("Komprimerade arkiv" if lang=="sv" else "Compressed archives") in detail
    for page in range(PAGES):
        view=build_view(state,None,False,24,200,lang,page)
        assert len(view["rows"])<=ROWS and view["percent"]==100
running=dict(state,phase="running",counts=dict(counts,checked=5224,created=109),started=195)
for page in range(PAGES):
    v=build_view(running,None,True,24,200,"en",page)
    assert v["phase"]=="Indexing" and v["percent"]==49 and v["time"]=="Elapsed: 5.0 s"
    assert "Complete" not in str(v) and "5224 / 10449" in v["progress"]
assert "After current run" in render(running,None,True,24,200,"en")
assert "Next automatic due" in render(state,None,True,24,200,"en")
discovering=dict(running,phase="discovering",counts={},discovery={"entries":523,"archives":401})
v=build_view(discovering,None,True,24,200,"en")
assert v["phase"]=="Reading library" and v["percent"] is None and "523" in v["progress"] and "401" in v["progress"]
assert dict(v["rows"])["New indexes"]=="—"
v=build_view(dict(discovering,phase="paused"),None,False,24,200,"en")
assert v["phase"].startswith("Paused") and v["percent"] is None
v=build_view(state,{"action":"start"},False,24,200,"en")
assert v["phase"]=="Waiting to start" and v["percent"] is None
assert language(SimpleNamespace(ISO_639_1=0,getLanguage=lambda _:"sv-SE"))=="sv"
assert language(SimpleNamespace(ISO_639_1=0,getLanguage=lambda _:"de"))=="en"
assert language(SimpleNamespace())=="en"

# Validate real bundled XML: all controls exist, unique IDs, buttons lead to valid controls.
xml=worker/"skin/Default/720p/script-rarturbo-status.xml"
tree=ET.parse(xml)
controls=tree.findall(".//control")
ids=[int(e.get("id")) for e in controls]
assert len(ids)==len(set(ids))
assert set([10,11,12,13,14,15,16,17,20,21,22]+list(range(100,110))+list(range(200,210)))<=set(ids)
assert tree.find("defaultcontrol").text=="20"
for e in controls:
    if e.get("type")=="button":
        assert all(int(e.find(k).text) in (20,21,22) for k in ("onleft","onright","onup","ondown"))

# Kodi-shaped dialog mocks with state changes during the *same* visible window.
class Control:
    def __init__(self): self.label=""; self.visible=True; self.width=0
    def setLabel(self,val): self.label=val
    def setVisible(self,val): self.visible=val
    def setWidth(self,val): self.width=val

dialogs=[]
class Window:
    def __init__(self,*args):
        assert args[0]=="script-rarturbo-status.xml"
        assert args[-2:]==("Default","720p")
        self.mock_controls={i:Control() for i in ids}
        self.close_calls=0
        dialogs.append(self)
    def getControl(self,i): return self.mock_controls[i]
    def setFocusId(self,i): self.focus=i
    def show(self): self.onInit()
    def close(self): self.close_calls+=1

with tempfile.TemporaryDirectory() as td:
    root=Path(td); script=root/"rarturbo_preindex_command.py"
    shutil.copyfile(worker/script.name,script)
    shutil.copytree(worker/"help",root/"resources/help")
    history=[]
    ui=SimpleNamespace(textviewer=lambda title,body:history.append((title,body)),
        notification=lambda title,body:history.append((title,body)))
    choices=iter([0,-1])
    ui.select=lambda *a:next(choices)
    native=SimpleNamespace(getAddonInfo=lambda key:{"profile":td,"path":td,"version":control.VERSION}[key],
        getSettingBool=lambda _:False,getSettingInt=lambda _:24)
    class Monitor:
        def __init__(self): self.steps=0
        def abortRequested(self): return False
        def waitForAbort(self,interval):
            dlg=dialogs[-1]; self.steps+=1
            if self.steps==1:
                assert dlg.mock_controls[11].label=="Läser bibliotek"
                assert not dlg.mock_controls[14].visible
                control.write(td,control.STATE_FILE,running)
            elif self.steps==2:
                assert dlg.mock_controls[11].label=="Indexerar"
                assert "5224 / 10449" in dlg.mock_controls[13].label
                assert dlg.mock_controls[14].visible and dlg.mock_controls[14].width>0
                page=dlg.page
                dlg.onClick(22)
                assert dlg.page==(page+1)%PAGES
                updated=dict(running,counts=dict(running["counts"],checked=9000,created=111),publication=dict(published=42,identical=5,not_published=0))
                control.write(td,control.STATE_FILE,updated)
            elif self.steps==3:
                assert "9000 / 10449" in dlg.mock_controls[13].label
                if dlg.page==1:
                    assert dlg.mock_controls[200].label=="48"
                if dlg.page==2:
                    assert dlg.mock_controls[201].label=="111"
                dlg.onClick(22)
                if dlg.page!=3: dlg.onClick(22)
                assert dlg.mock_controls[200].label=="42"
                control.write(td,control.STATE_FILE,state)
            elif self.steps==4:
                assert dlg.mock_controls[11].label=="Klar"
                assert "10449 / 10449" in dlg.mock_controls[13].label
                assert dlg.page==3  # live updates did not reset page or focus
                assert dlg.focus==20
                if len(dialogs)==1: dlg.onClick(20)
                else: dlg.onAction(SimpleNamespace(getId=lambda:92))
            else: raise AssertionError("dialog did not close")
            return False
    sys.modules["xbmc"]=SimpleNamespace(ISO_639_1=0,getLanguage=lambda _:"sv",Monitor=Monitor,
                                        log=lambda *a:None,LOGWARNING=1)
    sys.modules["xbmcaddon"]=SimpleNamespace(Addon=lambda _:native)
    sys.modules["xbmcgui"]=SimpleNamespace(Dialog=lambda:ui,WindowXMLDialog=Window)
    sys.modules["xbmcvfs"]=SimpleNamespace(translatePath=lambda p:p)
    for action in ("status","details"):
        control.write(td,control.STATE_FILE,discovering)
        sys.argv=[str(script),"vfs.rar.turbo",action]
        runpy.run_path(str(script),run_name="__main__")
        assert dialogs[-1].close_calls==1
    assert len(dialogs)==2 and not history,history
    saved=(root/control.STATE_FILE).read_bytes()
    for action in ("help","credits","changelog"):
        sys.argv=[str(script),"vfs.rar.turbo",action]
        runpy.run_path(str(script),run_name="__main__")
    assert len(history)==3
    assert "ChiefBlade" in history[1][1] and "spiff" in history[1][1]
    assert "ChatGPT" in history[1][1] and control.VERSION in history[2][1]
    assert saved==(root/control.STATE_FILE).read_bytes()
    assert not control.pending(td,None)
    sys.argv=[str(script),"vfs.rar.turbo","start"]
    runpy.run_path(str(script),run_name="__main__")
    assert control.pending(td,None)["action"]=="start"
print("Live status: discovery/indexing/completion, both views, pages, mouse/back and guide actions passed")
