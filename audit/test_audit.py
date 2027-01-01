# SPDX-License-Identifier: GPL-2.0-or-later
"""Offline tests using synthetic archives and a Kodi VFS-shaped adapter."""
import hashlib
import json
import os
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from urllib.parse import quote
import zlib

sys.path.insert(0,str(Path(__file__).parent/"script.rarturbo.audit"))
import default as audit
import headers
from cacheprobe import CacheProbe,cache_name
from publisher import Publisher,identity,filename


def root(path):
    return "rar://"+quote(str(path),safe="")+"/"


def block(kind,flags,body=b""):
    b=struct.pack("<BHH",kind,flags,len(body)+7)+body
    return struct.pack("<H",zlib.crc32(b)&65535)+b


class Stat:
    def __init__(self,path):
        self.s=os.stat(path)
    def st_size(self):return self.s.st_size
    def st_mtime(self):return int(self.s.st_mtime)


class Physical:
    """Track every read and fail the test if any payload byte was requested."""
    def __init__(self,path,mode,io):
        assert mode=="r"
        self.path=str(path)
        self.f=open(path,"rb")
        self.io=io
    def size(self):return os.fstat(self.f.fileno()).st_size
    def readBytes(self,n):
        start=self.f.tell()
        for a,b in self.io.payload.get(self.path,[]):
            assert not (start<b and start+n>a), (self.path,start,n,a,b)
        self.io.reads+=n
        return bytearray(self.f.read(n))
    def seek(self,p,whence):return self.f.seek(p,whence)
    def close(self):self.f.close()


class VFS:
    def __init__(self):
        self.payload={}
        self.reads=0
        self.listings=[]
        self.on_list=None
    def listdir(self,path):
        self.listings.append(path)
        if path.startswith("rar://"):
            return self.on_list(path)
        p=Path(path)
        return ([x.name for x in p.iterdir() if x.is_dir()],
                [x.name for x in p.iterdir() if x.is_file()])
    Stat=Stat
    def File(self,p,m):return Physical(p,m,self)


def archive(folder,vfs,*,name="sample",n=3,old=True,host=2,version=29,placeholder=100,unknown=False,compress=False):
    first=None
    names=[]
    for i in range(n):
        more=i<n-1
        path=folder/(name+(".rar" if i==0 else f".r{i-1:02d}") if old else name+f".part{i+1:02d}.rar")
        if first is None:first=path
        main=block(0x73,0x101 if i==0 else 1,b"\0"*6)
        flags=0x8160 | (1 if i else 0) | (2 if more else 0)
        data=b"x"*64
        total=64*n
        unpacked=(0xffffffffffffffff if unknown else placeholder) if 0<i<n-1 else total
        member=b"movie.bin"
        body=struct.pack("<IIBIIBBHI",64,unpacked&0xffffffff,host,0,0,version,0x33 if compress else 0x30,len(member),0x20)
        body+=struct.pack("<II",0,unpacked>>32)+member
        fh=block(0x74,flags,body)
        prefix=headers.SIGNATURE+main+fh
        path.write_bytes(prefix+data)
        vfs.payload[str(path)]=[(len(prefix),len(prefix)+len(data))]
        names.append(path)
    return root(first),names


def put_record(probe,r,vols=None):
    f,archive=cache_name(r)
    member=b"movie.bin"
    def s(text):
        b=text.encode() if isinstance(text,str) else text
        return struct.pack("<Q",len(b))+b
    body=b"RTI1"+s(archive)+s(member)
    if vols:
        body+=struct.pack("<QQ",64*len(vols),len(vols))
        for p in vols:
            st=p.stat()
            body+=s(p.name)+struct.pack("<QQQQ",st.st_size-64,64,st.st_size,int(st.st_mtime))
    body+=struct.pack("<Q",zlib.crc32(body))
    (Path(probe.path)/f).write_bytes(body)


class Tests(unittest.TestCase):
    def setUp(self):
        self.t=tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        self.path=Path(self.t.name)
        self.local=self.path/"local";self.local.mkdir()
        self.shared=self.path/"shared";self.shared.mkdir()
        self.media=str(self.path)+"/"
        self.v=VFS(); self.probe=CacheProbe(str(self.local))
    def inspect(self,r):
        return headers.inspect(r,self.v,lambda:True)
    def test_header_old_and_parts(self):
        for old in (True,False):
            r,paths=archive(self.path,self.v,old=old,name="old" if old else "part")
            p,d=self.inspect(r)
            self.assertEqual(d["volume_count"],3)
            self.assertEqual(d["packed_size_sum"],192)
            self.assertIn("raw_unpacked_sizes_differ_across_volumes",p["clues"])
            self.assertEqual({x[-1] for x in p["file_header_traits"]},{"smaller","total"})
            self.assertNotIn("split_flags_chain_mismatch",p["clues"])
            self.assertEqual(d["header_bytes_read"],sum(x.stat().st_size-64 for x in paths))
    def test_groups_and_unknown(self):
        g=headers.Groups()
        for i in range(2):
            r,_=archive(self.path,self.v,name=str(i),n=3+i,unknown=True,host=4,version=20)
            p,d=self.inspect(r)
            self.assertIn("file_unknown_unpacked_size",p["clues"])
            g.add(str(i),p,d)
        self.assertEqual(g.report()["groups"][0]["count"],2)
        self.assertEqual(len(g.report()["groups"]),1)
        self.assertEqual(len(g.report()["archives"]),2)
    def test_missing_part_rar5_single_and_crc(self):
        r,paths=archive(self.path,self.v,name="gap")
        paths[1].unlink()
        p,d=self.inspect(r)
        self.assertIn("volume_numbers_missing_or_duplicated",p["clues"])
        self.assertEqual(d["header_bytes_read"],0)
        f=self.path/"new.rar";f.write_bytes(headers.RAR5+b"anything")
        (self.path/"new.r00").write_bytes(b"untouched")
        p,d=self.inspect(root(f))
        self.assertEqual(p["formats"],["RAR5"])
        self.assertNotIn("single_volume",p["clues"])
        self.assertEqual(d["volume_count_discovered"],2)
        r,paths=archive(self.path,self.v,name="one",n=1,compress=True)
        p,d=self.inspect(r)
        self.assertIn("single_volume",p["clues"])
        self.assertIn("compressed_member",p["clues"])
        r,paths=archive(self.path,self.v,name="crc")
        b=bytearray(paths[0].read_bytes());b[7]^=1;paths[0].write_bytes(b)
        p,d=self.inspect(r)
        self.assertIn("header_crc_mismatch_or_legacy_layout",p["issues"])
    def test_cancel_header(self):
        r,_=archive(self.path,self.v)
        with self.assertRaises(InterruptedError):
            headers.inspect(r,self.v,lambda:False)
        self.assertEqual(self.v.reads,0)
    def test_targeted_retry_real_publisher(self):
        a,av=archive(self.path,self.v,name="already")
        b,bv=archive(self.path,self.v,name="localonly")
        c,cv=archive(self.path,self.v,name="recover")
        d,dv=archive(self.path,self.v,name="remain",unknown=True)
        e,ev=archive(self.path,self.v,name="invalid")
        roots={r:[] for r in (a,b,c,d,e)}
        put_record(self.probe,a,av);put_record(self.probe,b,bv)
        (self.local/cache_name(e)[0]).write_bytes(b"invalid")
        pub=Publisher(self.probe,self.media,str(self.shared),self.v.Stat,lambda:True)
        pub(a);pub.counts=dict.fromkeys(pub.counts,0)
        states=audit.inventory(roots,self.probe,self.media,str(self.shared),lambda:True,lambda n:None)
        selected=audit.targets(states,"retry_diagnose",True)
        self.assertEqual(selected,[b,c,d,e])
        def on_list(r):
            if r==c:put_record(self.probe,c,cv)
            if r==e:put_record(self.probe,e,ev)
            return [],["movie.bin"]
        self.v.on_list=on_list
        j=audit.process(selected,states,mode="retry_diagnose",probe=self.probe,media=self.media,folder=str(self.shared),
                        vfs=self.v,rpc=lambda s:None,ready=lambda:True,pause=lambda:True,progress=lambda *a:None,publisher=pub)
        self.assertTrue(j["complete"])
        self.assertEqual(j["counts"]["attempted"],3)
        self.assertEqual(j["counts"]["created"],1)
        self.assertEqual(j["counts"]["updated"],1)
        self.assertEqual(j["counts"]["local_recovered"],2)
        self.assertEqual(j["counts"]["shared_recovered"],3)
        self.assertEqual(j["publication"]["published"],3)
        self.assertEqual(j["diagnosis"]["diagnosed"],1)
        self.assertEqual(audit.targets(states,"retry_diagnose",True),[d])
        self.assertEqual([x for x in self.v.listings if x.startswith("rar://")],[c,d,e])
        self.assertEqual(j["diagnosis"]["archives"][0]["archive_id"],audit.archive_id(d))
        cov,exc,_=audit.coverage(roots,{},states,{},"version")
        self.assertEqual(cov["local_valid"],4)
        self.assertEqual(cov["shared_valid"],4)
        self.assertEqual(len(exc),1)
        self.assertNotIn(str(self.path),json.dumps(j))
        self.assertNotIn("rar://",json.dumps(j))
    def test_unknown_not_targeted_different_pair_visible(self):
        r,_=archive(self.path,self.v)
        s={r:(("unknown",None),("missing",None))}
        self.assertEqual(audit.targets(s,"retry",True),[])
        s={r:(("valid",b"a"),("valid",b"b"))}
        self.assertEqual(audit.targets(s,"retry",True),[])
        cov,exc,_=audit.coverage({r:[]},{},s,{},"v")
        self.assertEqual(cov["valid_pair_different_payload"],1)
        self.assertTrue(exc[0]["valid_pair_different_payload"])
    def test_partial_run(self):
        r,_=archive(self.path,self.v)
        s={r:(("missing",None),("missing",None))}
        j=audit.process([r],s,mode="retry",probe=self.probe,media=self.media,folder=str(self.shared),
                        vfs=self.v,rpc=lambda s:None,ready=lambda:False,pause=lambda:False,progress=lambda *a:None,publisher=None)
        self.assertFalse(j["complete"])
        self.assertEqual(j["counts"]["attempted"],0)
        self.assertEqual(self.v.listings,[])
    def test_kodi_entrypoint_report(self):
        import types
        from unittest.mock import patch
        r,vols=archive(self.path,self.v)
        native_profile=self.path/"native";native_profile.mkdir()
        (native_profile/"rarturbo-index").mkdir()
        probe=CacheProbe(str(native_profile/"rarturbo-index"))
        self.v.on_list=lambda path:([],["movie.bin"])
        settings={"rarturbo_enabled":True,"rarturbo_preindex_automatic":False,
                  "rarturbo_preindex_publish_shared":True,
                  "rarturbo_preindex_publish_media":self.media,
                  "rarturbo_preindex_publish_folder":str(self.shared)}
        addon=types.SimpleNamespace(getAddonInfo=lambda k:{"profile":str(native_profile),"version":"22.0.5.20"}[k],
                                    getSettingBool=lambda k:settings.get(k,False),
                                    getSettingString=lambda k:settings.get(k,""))
        def rpc(q):
            method=json.loads(q)["method"]
            key=dict(audit.LIBRARIES)[method]
            items=[{"file":r+"movie.bin","runtime":1800}] if key=="episodes" else []
            return json.dumps({"result":{key:items,"limits":{"end":len(items),"total":len(items)}}})
        messages=[]
        choices=iter([0,0])
        ui=types.SimpleNamespace(select=lambda *a:next(choices),ok=lambda *a:messages.append(a[1]))
        progress=types.SimpleNamespace(create=lambda *a:None,update=lambda *a:None,close=lambda:None,iscanceled=lambda:False)
        mon=types.SimpleNamespace(abortRequested=lambda:False,waitForAbort=lambda sec:False)
        xbmc=types.SimpleNamespace(Monitor=lambda:mon,Player=lambda:types.SimpleNamespace(isPlaying=lambda:False),
                                  getCondVisibility=lambda key:key=="System.AddonIsEnabled(vfs.rar.turbo)",
                                  executeJSONRPC=rpc,LOGERROR=4,log=lambda *a:None)
        xbmcvfs=types.SimpleNamespace(translatePath=lambda p:str(self.path) if p=="special://profile/" else p,
                                     listdir=self.v.listdir,Stat=self.v.Stat,File=self.v.File)
        def listing(path):
            put_record(probe,path,vols)
            return [],["movie.bin"]
        self.v.on_list=listing
        with patch.dict(sys.modules,{"xbmc":xbmc,"xbmcaddon":types.SimpleNamespace(Addon=lambda *a:addon),
                        "xbmcgui":types.SimpleNamespace(Dialog=lambda:ui,DialogProgress=lambda:progress),
                        "xbmcvfs":xbmcvfs}):
            audit.main()
        files=list(self.path.glob("RAR-Turbo-Audit-*.json"))
        self.assertEqual(len(files),1,messages)
        report=json.loads(files[0].read_text())
        self.assertEqual(report["schema"],3)
        self.assertEqual(report["audit_version"],"0.5.1")
        self.assertEqual(report["native_version"],"22.0.5.20")
        self.assertEqual(report["before_counts"]["local_valid"],0)
        self.assertEqual(report["counts"]["local_valid"],1)
        self.assertEqual(report["counts"]["shared_valid"],1)
        self.assertEqual(report["remaining_targets"],0)
        self.assertTrue(report["complete"])
        self.assertEqual(report["targeted"]["diagnosis"]["diagnosed"],0)
        self.assertEqual(settings["rarturbo_preindex_automatic"],False)

    def test_old_fixtures_optional(self):
        fixtures=Path("/tmp/rar16")
        if not (fixtures/"win32-small"/"legacy.rar").exists():
            self.skipTest("Optional prior synthetic regression fixtures absent")
        for name in ("win32-small","win32-near","mac-unknown","unix-small","unix-unknown-reject","mac-mixed-reject"):
            r=root(fixtures/name/"legacy.rar")
            p,d=self.inspect(r)
            self.assertIn("RAR1.5-4.x",p["formats"])
            self.assertNotIn("header_crc_mismatch_or_legacy_layout",p["issues"])
            self.assertIn("raw_unpacked_sizes_differ_across_volumes",p["clues"])
            self.assertLess(d["header_bytes_read"],d["packed_size_sum"]/10)


if __name__=="__main__":
    unittest.main(verbosity=2)
