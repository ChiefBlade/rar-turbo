# SPDX-License-Identifier: GPL-2.0-or-later
"""Deterministic tests for scheduling, fast incremental, classifications and CRC proof."""
import json
import os
from pathlib import Path
import random
import struct
import sys
import tempfile
import zlib
from types import SimpleNamespace
from urllib.parse import quote

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"worker"))
import control
import exclusions
import engine
import headers
from cacheprobe import CacheProbe,cache_name
from retry import RetryJournal


def root(path): return "rar://"+quote(str(path),safe="")+"/"

def rpc(request):
    p=json.loads(request); method=p["method"]; start=p["params"]["limits"]["start"]
    if method=="VideoLibrary.GetMovies":
        items=[{"file":root("/media/a.rar")+"a.mkv"},{"file":root("/media/a.rar")+"a.srt"},
               {"file":root("/media/b.rar")+"one.srt"},{"file":root("/media/b.rar")+"two.smi"}]
        return json.dumps({"result":{"movies":items,"limits":{"end":len(items),"total":len(items)}}})
    key={"VideoLibrary.GetEpisodes":"episodes","VideoLibrary.GetMusicVideos":"musicvideos"}[method]
    return json.dumps({"result":{key:[],"limits":{"end":0,"total":0}}})

def test_core():
    assert control.deadline({},24,100)==100
    assert control.deadline({"finished":100,"result":"complete"},3,200)==10900
    assert control.deadline({"finished":100,"result":"failed"},24,200)==1000
    assert control.deadline({"finished":1000},1,200)==200
    assert control.engine_version(".20")==".20"
    assert control.engine_version("22.0.5.19")=="22.0.5.18"
    assert control.engine_version("22.0.5.20")=="22.0.5.18"
    assert control.engine_version("22.0.5.21")=="22.0.5.18"
    assert control.engine_version("22.0.5.22")=="22.0.5.22"
    assert control.interval(168)==168 and control.interval(2)==2 and control.interval(169)==24
    with tempfile.TemporaryDirectory() as td:
        cmd=control.command(td,"start")
        assert control.pending(td,None)["id"]==cmd["id"]
        assert control.pending(td,cmd["id"]) is None
        assert control.command(td,"cancel")["action"]=="cancel"
        with control.run_lock(td):
            try:
                with control.run_lock(td): raise AssertionError("parallel lock")
            except OSError: pass
        with control.run_lock(td): pass
        fp="a"*64; aid="b"*64
        exclusions.save_exclusions(td,"22.0.5.18",{aid:{"kind":"compressed","fingerprint":fp}})
        assert exclusions.read_exclusions(td,"22.0.5.19")[aid]["fingerprint"]==fp
        assert exclusions.read_exclusions(td,"22.0.5.20")[aid]["fingerprint"]==fp
        assert exclusions.read_exclusions(td,"22.0.5.21")[aid]["fingerprint"]==fp
        assert not exclusions.read_exclusions(td,"22.0.5.22")
        roots=engine.discover(rpc,lambda:True)
        assert len(roots)==2 and roots[root("/media/a.rar")] and not roots[root("/media/b.rar")]
        probe=CacheProbe(td)
        name,_=cache_name(root("/media/a.rar"))
        Path(td,name).write_bytes(b"index placeholder: fast path must not read file")
        calls=[]
        vfs=SimpleNamespace(listdir=lambda r:calls.append(r),Stat=lambda _:None)
        counts,complete=engine.run(roots,probe,vfs,lambda:True,lambda:True,RetryJournal(None,""),{},None,False,lambda _:None)
        assert complete and counts["existing_unchecked"]==1 and counts["subtitle_references"]==1 and not calls
        # A genuinely missing root is attempted, recorded, then deferred.
        missing=root("/media/c.rar")
        known={}
        orig=engine.inspect
        engine.inspect=lambda *a:({"clues":[]},{"exclusion":{"kind":"compressed","fingerprint":fp}})
        try:
            vfs.listdir=lambda r:([],["movie.mkv"])
            journal=RetryJournal(None,"")
            counts,complete=engine.run({missing:True},probe,vfs,lambda:True,lambda:True,journal,known,None,False,lambda _:None)
            assert complete and counts["attempted"]==1 and known[exclusions.archive_id(missing)]["kind"]=="compressed"
            origfp=engine.current_fingerprint
            engine.current_fingerprint=lambda *a:fp
            try:
                counts,complete=engine.run({missing:True},probe,vfs,lambda:True,lambda:True,journal,known,None,False,lambda _:None)
                assert complete and counts["attempted"]==0 and counts["excluded_compressed"]==1
                engine.current_fingerprint=lambda *a:"changed"
                counts,complete=engine.run({missing:True},probe,vfs,lambda:True,lambda:True,journal,known,None,False,lambda _:None)
                assert complete and counts["deferred"]==1 and not known
            finally: engine.current_fingerprint=origfp
        finally: engine.inspect=orig
        counts,complete=engine.run(roots,probe,vfs,lambda:False,lambda:True,RetryJournal(None,""),{},None,False,lambda _:None)
        assert not complete and counts["checked"]==0


def header(kind,flags,body):
    raw=struct.pack("<BHH",kind,flags,7+len(body))+body
    return struct.pack("<H",zlib.crc32(raw)&0xffff)+raw

class File:
    def __init__(self,path,mode): self.f=open(path,"rb")
    def size(self): return os.fstat(self.f.fileno()).st_size
    def seek(self,offset,whence): return self.f.seek(offset,whence)
    def readBytes(self,n): return self.f.read(n)
    def close(self): self.f.close()

class VFS:
    File=File
    def Stat(self,p):
        s=os.stat(p)
        return SimpleNamespace(st_size=lambda:s.st_size,st_mtime=lambda:int(s.st_mtime))
    def listdir(self,p): return [], sorted(os.listdir(p))


def test_tail():
    r=random.Random(44)
    for n in (1,17,100,10000):
        a,b=r.randbytes(n),r.randbytes(n*2)
        assert headers.crc_combine(zlib.crc32(a),zlib.crc32(b),len(b))==zlib.crc32(a+b)
    with tempfile.TemporaryDirectory() as td:
        p=Path(td)
        logical=r.randbytes(320010)
        chunks=[logical[i:i+64000] for i in range(0,len(logical),64000)]
        for i,chunk in enumerate(chunks):
            more=i<len(chunks)-1
            if not more: chunk+=b"surplus"*100
            unpacked=len(logical)+5000 if i and more else len(logical)
            crc=zlib.crc32(chunk if more else logical)
            name=b"movie.bin"
            body=struct.pack("<IIBIIBBHI",len(chunk),unpacked,2,crc,0x58210000,29,0x30,len(name),0x20)
            body+=struct.pack("<II",0,0)+name
            blob=headers.SIGNATURE+header(0x73,0x0101,b"\0"*6)+header(0x74,0x8160|bool(i)|(2 if more else 0),body)+chunk
            (p/("test.rar" if not i else f"test.r{i-1:02d}")).write_bytes(blob)
        archive=root(p/"test.rar")
        _,detail=headers.inspect(archive,VFS(),lambda:True)
        assert detail["stored_tail_check"]["result"]=="crc_match",detail.get("stored_tail_check")
        assert detail["stored_tail_check"]["surplus_bytes"]==700
        assert detail["exclusion"]["kind"]=="stored_tail_crc_match"
        # Change logical data in last volume, not headers. CRC must now fail.
        last=p/f"test.r{len(chunks)-2:02d}"
        raw=bytearray(last.read_bytes()); raw[-701]^=1; last.write_bytes(raw)
        _,detail=headers.inspect(archive,VFS(),lambda:True)
        assert detail["stored_tail_check"]["result"]=="crc_mismatch" and "exclusion" not in detail

test_core()
test_tail()
print("Scheduler, incremental skips, shared lock, old exclusions and bounded CRC checks passed")
