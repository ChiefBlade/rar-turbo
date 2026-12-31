# SPDX-License-Identifier: GPL-2.0-or-later
"""Validate the full portable RTI2/RTI3 listing and return unique volume metadata."""
import struct
import zlib

MAX_BYTES=4*1024*1024
MAX_VOLUMES=4096
MAX_EXTENTS=16384
MAX_MEMBERS=256


def safe_name(s, ascii_only=False):
    return (bool(s) and s not in (".","..") and
            len(s.encode("utf-8"))<=8192 and
            not any(ord(c)<32 or 127<=ord(c)<=159 or
                    (ascii_only and ord(c)>=127) or c in "/\\:?#%@|" for c in s))


def decode(data, archive):
    hierarchical=data[:4]==b"RTI3"
    if not 20<=len(data)<=MAX_BYTES or data[:4] not in (b"RTI2",b"RTI3"):
        return None
    end=len(data)-8
    if struct.unpack_from("<Q",data,end)[0]!=zlib.crc32(data[:end]):
        return None
    pos=4
    def number():
        nonlocal pos
        if pos+8>end: raise ValueError()
        n=struct.unpack_from("<Q",data,pos)[0];pos+=8
        if n>2**63-1: raise ValueError()
        return n
    def name(ascii_only=False, path=False):
        nonlocal pos
        n=number()
        if not 1<=n<=8192 or pos+n>end: raise ValueError()
        s=data[pos:pos+n].decode("utf-8");pos+=n
        if not all(safe_name(part,ascii_only) for part in (s.split("/") if path else [s])): raise ValueError()
        return s
    try:
        if name(True)!=archive: return None
        members=number()
        if not (1 if hierarchical else 2)<=members<=MAX_MEMBERS: return None
        seen_names={};seen_volumes=set();volumes=[]
        extended=False
        previous=None;last_end=0;last_size=0;last_modified=0
        count=0;split=False
        for _ in range(members):
            member=name(path=hierarchical)
            kind=number() if hierarchical else 0
            if member in seen_names or kind>2: return None
            seen_names[member]=kind==1
            extended |= bool(kind or "/" in member)
            total,n=number(),number()
            if (not 1<=n<=MAX_VOLUMES or count+n>MAX_EXTENTS or
                (kind and (total!=0 or n!=1)) or (not kind and not total)): return None
            count+=n;split|=n>1
            subtotal=0;member_volumes=set()
            for _ in range(n):
                volume=name(True)
                physical,length,size,modified=(number() for _ in range(4))
                if volume in member_volumes: return None
                member_volumes.add(volume)
                if volume!=previous:
                    if (previous is None and volume!=archive) or volume in seen_volumes or len(volumes)>=MAX_VOLUMES:
                        return None
                    seen_volumes.add(volume)
                    previous=volume;last_end=0;last_size=size;last_modified=modified
                    volumes.append((volume,size,modified))
                if (size!=last_size or modified!=last_modified or not modified or
                    physical<last_end or not size or (bool(length)==bool(kind)) or physical+length>size):
                    return None
                subtotal+=length;last_end=physical+length
            if subtotal!=total: return None
        for member in seen_names:
            parts=member.split("/")
            if any(seen_names.get("/".join(parts[:i])) is False for i in range(1,len(parts))): return None
        if pos!=end or not split or len(volumes)<2 or hierarchical!=extended: return None
        return volumes
    except (ValueError,UnicodeError,struct.error):
        return None
