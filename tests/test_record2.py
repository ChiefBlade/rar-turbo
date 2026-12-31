# SPDX-License-Identifier: GPL-2.0-or-later
"""Cross-language compatibility and publication validation."""
import sys
import struct
import zlib
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"worker"))
import record2
from cacheprobe import record_digest
from incremental import endpoints

b=Path(sys.argv[1]).read_bytes()
expected=[("a.rar",1000,123),("a.r00",1000,124)]
assert record2.decode(b,"a.rar")==expected
assert record_digest(b,"a.rar")
assert endpoints(b,"a.rar",True)==expected
assert endpoints(b,"a.rar")==expected
assert not record2.decode(b,"no.rar")
assert not record2.decode(b[:-1]+bytes([b[-1]^1]),"a.rar")
# CRC-correct attempted overlap in the first member's physical offset.
bad=bytearray(b[:-8]);pos=4
def skipname():
    global pos
    n=struct.unpack_from("<Q",bad,pos)[0];pos+=8+n
skipname();pos+=8;skipname();pos+=16;skipname()
struct.pack_into("<Q",bad,pos,1000)
bad+=struct.pack("<Q",zlib.crc32(bad))
assert not record_digest(bad,"a.rar")
# RTI1 UTF8 member remains publishable; physical filenames remain ASCII.
def name(s):
    v=s.encode("utf-8")
    return struct.pack("<Q",len(v))+v
r=b"RTI1"+name("a.rar")+name("Göta.bin")+struct.pack("<QQ",100,2)
r+=name("a.rar")+struct.pack("<QQQQ",20,50,1000,123)
r+=name("a.r00")+struct.pack("<QQQQ",20,50,1000,124)
r+=struct.pack("<Q",zlib.crc32(r))
assert endpoints(r,"a.rar",True)==expected
print("RTI2 C++/Python cross-format, invalid record and Unicode RTI1 tests passed")

new=Path(sys.argv[1]+".rti3").read_bytes()
assert new[:4]==b"RTI3"
assert record2.decode(new,"a.rar")==expected
assert record_digest(new,"a.rar")
assert endpoints(new,"a.rar",True)==expected
assert not record2.decode(new,"wrong.rar")
# Recompute CRC after attempting to turn a zero-byte directory into data.
bad=bytearray(new[:-8])
loc=bad.index(b"Video",bad.index("Video/Göta.bin".encode())+len("Video/Göta.bin".encode()))+len("Video")
struct.pack_into("<Q",bad,loc,0)
bad+=struct.pack("<Q",zlib.crc32(bad))
assert not record2.decode(bad,"a.rar")
print("RTI3 cross-language directory and zero byte markers passed")
