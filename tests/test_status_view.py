# SPDX-License-Identifier: GPL-2.0-or-later
"""Status views and installed user guide actions, independent of Kodi UI."""
from pathlib import Path
from types import SimpleNamespace
import sys
import tempfile
import runpy
import shutil
import xml.etree.ElementTree as ET
import re
worker=Path(__file__).resolve().parents[1]/"worker"
sys.path.insert(0,str(worker))
import control
from status_view import render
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
    for value in ("10449 / 10449","10362","3.5 s"): assert value in summary
    for value in ("48","36","CRC"): assert value in detail
    assert "Next automatic due" not in summary
    assert ("Komprimerade arkiv" if lang=="sv" else "Compressed archives") in detail
assert "Next run is scheduled after this pass." in render(dict(state,phase="running",started=195),None,True,24,200,"en")
assert "Next automatic due" in render(state,None,True,24,200,"en")
assert language(SimpleNamespace(ISO_639_1=0,getLanguage=lambda _:"sv-SE"))=="sv"
assert language(SimpleNamespace(ISO_639_1=0,getLanguage=lambda _:"de"))=="en"
assert language(SimpleNamespace())=="en"
with tempfile.TemporaryDirectory() as td:
    root=Path(td); script=root/"rarturbo_preindex_command.py"
    shutil.copyfile(worker/script.name,script)
    shutil.copytree(worker/"help",root/"resources/help")
    history=[]
    ui=SimpleNamespace(textviewer=lambda title,body:history.append((title,body)),
        notification=lambda title,body:history.append((title,body)))
    choices=iter([0,-1])
    ui.select=lambda *a:next(choices)
    native=SimpleNamespace(getAddonInfo=lambda key:{"profile":td,"version":control.VERSION}[key],
        getSettingBool=lambda _:False,getSettingInt=lambda _:24)
    sys.modules["xbmc"]=SimpleNamespace(ISO_639_1=0,getLanguage=lambda _:"sv")
    sys.modules["xbmcaddon"]=SimpleNamespace(Addon=lambda _:native)
    sys.modules["xbmcgui"]=SimpleNamespace(Dialog=lambda:ui)
    sys.modules["xbmcvfs"]=SimpleNamespace(translatePath=lambda p:p)
    control.write(td,control.STATE_FILE,state)
    saved=(root/control.STATE_FILE).read_bytes()
    for action in ("status","details","help","credits","changelog"):
        sys.argv=[str(script),"vfs.rar.turbo",action]
        runpy.run_path(str(script),run_name="__main__")
    assert len(history)==5
    assert "Detaljerad" in history[1][0]
    assert "ChiefBlade" in history[3][1] and "spiff" in history[3][1]
    assert "ChatGPT" in history[3][1] and control.VERSION in history[4][1]
    assert saved==(root/control.STATE_FILE).read_bytes()
    assert not control.pending(td,None)
    sys.argv=[str(script),"vfs.rar.turbo","start"]
    runpy.run_path(str(script),run_name="__main__")
    assert control.pending(td,None)["action"]=="start"
print("Bilingual status, guide, credits and read-only actions passed")
