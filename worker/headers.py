# SPDX-License-Identifier: GPL-2.0-or-later
"""Bounded read-only RAR4 observations through Kodi's physical-file VFS.

No archive extraction or full-file hashing. Only a narrowly bounded final-volume CRC check for a stored-size anomaly may read payload. RAR5 and SFX are
classified but not parsed. Diagnostic clues are not decoder rejection reasons.
"""
import collections
import hashlib
import json
import re
import struct
import zlib
from cacheprobe import archive_path

SIGNATURE = b"Rar!\x1a\x07\x00"
RAR5 = b"Rar!\x1a\x07\x01"
TYPES = {0x73:"main",0x74:"file",0x75:"comment",0x76:"av",0x77:"old_service",0x78:"protect",0x79:"sign",0x7a:"service",0x7b:"end"}


def u16(b, i):
    return struct.unpack_from("<H", b, i)[0]


def u32(b, i):
    return struct.unpack_from("<I", b, i)[0]


def gate(ready):
    if not ready():
        raise InterruptedError()


def volume_paths(root, vfs, ready):
    source = archive_path(root)
    if not (source.startswith(("smb://", "/")) or re.match(r"^[A-Za-z]:/", source)):
        return [], ["unsupported_source_scheme"]
    parent, sep, first = source.rpartition("/")
    if not sep or not first.lower().endswith(".rar"):
        return [], ["invalid_first_volume"]
    # Preserve the library's SMB identity without exposing it in the report.
    # Do not guess URI escaping for ambiguous literal filenames.
    if any(c in first for c in "/\\%?#|@:") or any(ord(c)<32 for c in first):
        return [], ["ambiguous_filename"]
    gate(ready)
    _, names = vfs.listdir(parent + "/")
    matches = [n for n in names if n.casefold() == first.casefold()]
    if len(matches) != 1:
        return [], ["first_volume_missing_or_ambiguous"]
    first = matches[0]
    part = re.fullmatch(r"(.+)\.part(\d{1,8})\.rar", first, re.I)
    if part:
        pat = re.compile(re.escape(part[1])+r"\.part(\d{1,8})\.rar", re.I)
        start = int(part[2])
        rows = [(int(m[1]), n) for n in names for m in [pat.fullmatch(n)] if m]
        if start not in (0, 1) or min(x[0] for x in rows) != start:
            return [], ["not_first_part"]
    else:
        start = 0
        pat = re.compile(re.escape(first[:-4])+r"\.([r-z])(\d{2})", re.I)
        rows = [(0, first)] + [(1+(ord(m[1].lower())-ord("r"))*100+int(m[2]), n)
                                for n in names for m in [pat.fullmatch(n)] if m]
    if len(rows) > 4096:
        return [], ["volume_count_limit"]
    rows.sort()
    if [n for n, _ in rows] != list(range(start,start+len(rows))):
        return [], ["volume_numbers_missing_or_duplicated"]
    return [(parent+"/"+name, name) for _, name in rows], []


def parse_volume(path, name, vfs, ready, byte_budget=2*1024*1024, header_budget=4096):
    result = {"name": name, "headers": [], "issues": [], "bytes_read": 0}
    gate(ready)
    info = vfs.Stat(path)
    size, mtime = int(info.st_size()), int(info.st_mtime())
    result.update(size=size, mtime=mtime)
    f = vfs.File(path, "r")
    def read(n):
        gate(ready)
        data = bytes(f.readBytes(n)) if n else b""
        result["bytes_read"] += len(data)
        return data
    try:
        if int(f.size()) != size:
            result["issues"].append("size_changed_or_open_failed")
            return result
        signature = read(min(7,size))
        if signature != SIGNATURE:
            result["format"] = "RAR5" if signature == RAR5 else "unknown_or_SFX"
            result["issues"].append("unsupported_signature_not_parsed")
            return result
        result["format"] = "RAR1.5-4.x"
        offset = 7
        for _ in range(header_budget):
            gate(ready)
            if offset == size:
                result["issues"].append("physical_EOF_without_end_header")
                break
            if offset > size-7:
                result["issues"].append("truncated_base_header")
                break
            if f.seek(offset, 0) != offset:
                result["issues"].append("seek_failed")
                break
            if result["bytes_read"]+7 > byte_budget:
                result["issues"].append("diagnostic_byte_budget_reached")
                break
            prefix = read(7)
            if len(prefix) != 7:
                result["issues"].append("truncated_base_header")
                break
            crc, typ, flags, headsize = struct.unpack("<HBHH", prefix)
            if headsize < 7 or offset+headsize > size:
                result["issues"].append("invalid_header_size")
                break
            if result["bytes_read"]+headsize-7 > byte_budget:
                result["issues"].append("diagnostic_byte_budget_reached")
                break
            tail = read(headsize-7)
            if len(tail) != headsize-7:
                result["issues"].append("truncated_header")
                break
            h = prefix+tail
            row = {"offset":offset,"type":TYPES.get(typ, "unknown_%02x"%typ),
                   "flags":"0x%04x"%flags,"header_size":headsize,
                   "header_crc_matches_full_header":(zlib.crc32(h[2:])&0xffff)==crc}
            result["headers"].append(row)
            # Do not trust a corrupt/unsupported header as a payload offset.
            if not row["header_crc_matches_full_header"]:
                result["issues"].append("header_crc_mismatch_or_legacy_layout")
                break
            if typ not in TYPES:
                result["issues"].append("unsupported_header_type")
                break
            datasize = 0
            if flags & 0x8000:
                if headsize < 11:
                    result["issues"].append("truncated_long_block")
                    break
                datasize = u32(h, 7)
            if typ == 0x73:
                row.update(volume=bool(flags&1), solid=bool(flags&8), new_numbering=bool(flags&0x10),
                           encrypted_headers=bool(flags&0x80), first_volume=bool(flags&0x100))
                if row["encrypted_headers"]:
                    result["issues"].append("encrypted_headers_not_parsed")
                    break
            elif typ in (0x74, 0x7a):
                if headsize < 32:
                    result["issues"].append("truncated_file_header")
                    break
                packed, unpacked = u32(h,7), u32(h,11)
                host, version, method = h[15], h[24], h[25]
                namelen = u16(h,26)
                namepos = 32
                if flags & 0x100:
                    if headsize < 40:
                        result["issues"].append("truncated_large_sizes")
                        break
                    packed |= u32(h,32)<<32
                    unpacked |= u32(h,36)<<32
                    namepos = 40
                if namepos+namelen > headsize:
                    result["issues"].append("truncated_member_name")
                    break
                raw = h[namepos:namepos+namelen]
                datasize = packed
                attr = u32(h,28)
                row.update(packed_size=packed, unpacked_size_raw=unpacked, file_crc32=u32(h,16),
                           unknown_unpacked_size=unpacked==(0xffffffffffffffff if flags&0x100 else 0xffffffff),
                           host_os=host, unpack_version=version, method="0x%02x"%method, stored=method==0x30,
                           split_before=bool(flags&1), split_after=bool(flags&2),
                           encrypted=bool(flags&4), solid=bool(flags&0x10),
                           directory=(flags&0xe0)==0xe0, unix_symlink=host==3 and (attr&0xf000)==0xa000,
                           unicode_name=bool(flags&0x200),
                           member_hash=hashlib.sha256(raw).hexdigest(),
                           payload_offset=offset+headsize, payload_end=offset+headsize+packed)
            elif typ == 0x7b:
                row.update(next_volume=bool(flags&1), archive_crc_present=bool(flags&2),
                           recovery_space=bool(flags&4), volume_number_present=bool(flags&8))
                pos=7
                if flags&2:
                    if pos+4>headsize:
                        result["issues"].append("truncated_end_crc")
                        break
                    pos+=4
                if flags&8:
                    if pos+2>headsize:
                        result["issues"].append("truncated_end_volume_number")
                        break
                    row["volume_number"]=u16(h,pos)
                row["bytes_after_end_header"]=size-offset-headsize
                break
            row["data_size"]=datasize
            nextoffset=offset+headsize+datasize
            if nextoffset>size:
                result["issues"].append("block_data_extends_past_EOF")
                break
            offset=nextoffset
        else:
            result["issues"].append("header_count_limit_reached")
        gate(ready)
        after=vfs.Stat(path)
        if (int(after.st_size()),int(after.st_mtime())) != (size,mtime):
            result["issues"].append("changed_while_reading")
        return result
    finally:
        f.close()


def summarize(volumes, issues, discovered):
    files = [h for v in volumes for h in v["headers"] if h["type"]=="file"]
    clean = [h for h in files if "packed_size" in h]
    main = [h for v in volumes for h in v["headers"] if h["type"]=="main" and "volume" in h]
    end = [h for v in volumes for h in v["headers"] if h["type"]=="end" and "next_volume" in h]
    clues = set(issues)
    n = len(volumes)
    if discovered == 1: clues.add("single_volume")
    if n < discovered: clues.add("partial_volume_inspection")
    raw = {h["unpacked_size_raw"] for h in clean}
    packed = sum(h["packed_size"] for h in clean)
    if n and len(main)!=n: clues.add("main_header_count_mismatch")
    if n and any(sum(h["type"]=="file" and "packed_size" in h for h in v["headers"])!=1 for v in volumes):
        clues.add("file_header_count_not_one_per_volume")
    if any(not h["volume"] or h["solid"] or h["encrypted_headers"] for h in main):
        clues.add("archive_flags_not_eligible")
    for flag in ("encrypted","solid","directory","unix_symlink","unknown_unpacked_size"):
        if any(h[flag] for h in clean):
            clues.add("file_"+flag)
    if any(not h["stored"] for h in clean): clues.add("compressed_member")
    if any(h["packed_size"]<=0 for h in clean): clues.add("empty_member_segment")
    if len(raw)>1: clues.add("raw_unpacked_sizes_differ_across_volumes")
    if len({h["member_hash"] for h in clean})>1: clues.add("raw_member_names_differ")
    if n and len(clean)==n:
        if any(h["split_before"]!=(i>0) or h["split_after"]!=(i<n-1) for i,h in enumerate(clean)):
            clues.add("split_flags_chain_mismatch")
    if len(raw)==1 and packed not in raw: clues.add("sum_packed_sizes_differs_from_raw_unpacked_size")
    if any(v.get("mtime",0)<=0 for v in volumes): clues.add("missing_or_nonpositive_filesystem_mtime")
    all_issues = sorted({i for v in volumes for i in v["issues"]})
    def relation(h):
        if h["unknown_unpacked_size"]: return "unknown"
        return "total" if h["unpacked_size_raw"]==packed else "smaller" if h["unpacked_size_raw"]<packed else "larger"
    # Structural pattern is deliberately independent of exact titles, sizes,
    # counts of interior volumes, timestamps and CRC values.
    pattern = {"formats":sorted({v.get("format","unreadable") for v in volumes}),
               "clues":sorted(clues), "issues":all_issues,
               "file_header_traits":sorted({(h["host_os"],h["unpack_version"],h["method"],
                                            h["flags"],relation(h)) for h in clean}),
               "main_flags":sorted({h["flags"] for h in main}),
               "end_flags":sorted({h["flags"] for h in end}),
               "header_types":sorted({h["type"] for v in volumes for h in v["headers"]}),
               "first_size_relation":relation(clean[0]) if clean else None,
               "last_size_relation":relation(clean[-1]) if clean else None}
    # Keep one representative first/middle/last volume per group; bound the
    # number of example headers as malformed/multi-member archives can be large.
    indices = sorted({0,n//2,n-1}) if n else []
    examples = []
    for i in indices:
        v=volumes[i]
        example={k:val for k,val in v.items() if k not in ("headers","name","mtime")}
        example["volume_index"]=i
        example["header_count"]=len(v["headers"])
        example["headers"]=[{k:val for k,val in h.items() if k!="member_hash"} for h in v["headers"][:16]]
        examples.append(example)
    detail={"volume_count":n, "file_header_count":len(files), "packed_size_sum":packed,
            "first_raw_size":clean[0]["unpacked_size_raw"] if clean else None,
            "last_raw_size":clean[-1]["unpacked_size_raw"] if clean else None,
            "raw_size_distinct_count":len(raw), "header_bytes_read":sum(v.get("bytes_read",0) for v in volumes),
            "example_volumes":examples}
    return pattern, detail


def fingerprint(rows):
    # No paths or credentials in persisted classifications; include all volume
    # names, sizes and mtimes, in discovered order. Not a payload integrity check.
    if not rows or any(size<=0 or mtime<=0 for _,size,mtime in rows):
        return None
    return hashlib.sha256(json.dumps(rows,ensure_ascii=True,separators=(",",":")).encode()).hexdigest()


def current_fingerprint(root,vfs,ready):
    try:
        paths,issues=volume_paths(root,vfs,ready)
        if issues: return None
        rows=[]
        for path,name in paths:
            gate(ready)
            st=vfs.Stat(path)
            rows.append((name,int(st.st_size()),int(st.st_mtime())))
        return fingerprint(rows)
    except InterruptedError:
        raise
    except Exception:
        return None


def crc_combine(left,right,length):
    """CRC32 of concatenated data using two component CRCs and right length."""
    def times(mat,val):
        out=0; i=0
        while val:
            if val&1: out^=mat[i]
            val>>=1; i+=1
        return out
    def square(mat): return [times(mat,row) for row in mat]
    odd=[0xedb88320]+[1<<i for i in range(31)]
    even=square(odd); odd=square(even)
    while length:
        even=square(odd)
        if length&1: left=times(even,left)
        length>>=1
        if not length: break
        odd=square(even)
        if length&1: left=times(odd,left)
        length>>=1
    return (left^right)&0xffffffff


def check_stored_tail(root,paths,volumes,files,vfs,ready):
    """Corroborate a final-volume suffix, NOT an index or full payload CRC test.

    Earlier volume CRCs are header claims, not recomputed. Read at most 64 MiB
    of the logical last volume only. Reject anything except the observed
    old, unencrypted, non-solid Win32 Stored split pattern.
    """
    if len(files)!=len(paths) or len(files)<4 or any(
        sum(h["type"]=="file" for h in v["headers"])!=1 or
        any(h["type"] not in ("main","file","end") for h in v["headers"])
        for v in volumes): return None
    if len({h["member_hash"] for h in files})!=1: return None
    for i,h in enumerate(files):
        if (not h["stored"] or h["host_os"]!=2 or h["unpack_version"]!=29 or
            h["encrypted"] or h["solid"] or h["directory"] or h["unix_symlink"] or
            h["unknown_unpacked_size"] or h["split_before"]!=(i>0) or
            h["split_after"]!=(i<len(files)-1) or h["packed_size"]<=0 or
            h.get("file_crc32") is None or h["file_crc32"]==0xffffffff): return None
    expected=files[0]["unpacked_size_raw"]
    interior={h["unpacked_size_raw"] for h in files[1:-1]}
    if expected!=files[-1]["unpacked_size_raw"] or len(interior)!=1 or next(iter(interior))<=expected:
        return None
    prior=sum(h["packed_size"] for h in files[:-1])
    logical=expected-prior
    packed=files[-1]["packed_size"]
    if not 0<logical<packed or logical>64*1024*1024 or packed-logical>64*1024*1024: return None
    result={"declared_bytes":expected,"prefix_bytes":prior,"logical_last_bytes":logical,
            "surplus_bytes":packed-logical,"prior_crc_source":"header_claims",
            "result":"unverified"}
    try:
        combined=0
        for h in files[:-1]:
            combined=crc_combine(combined,h["file_crc32"],h["packed_size"])
        gate(ready)
        tail=paths[-1][0]
        f=vfs.File(tail,"r")
        try:
            if int(f.size())!=volumes[-1]["size"] or f.seek(files[-1]["payload_offset"],0)!=files[-1]["payload_offset"]:
                return result
            crc=0; left=logical
            while left:
                gate(ready)
                n=min(left,1024*1024)
                data=bytes(f.readBytes(n))
                if len(data)!=n: return result
                crc=zlib.crc32(data,crc)
                left-=n
        finally: f.close()
        sig=fingerprint([(v.get("name",""),v.get("size",0),v.get("mtime",0)) for v in volumes])
        if not sig or current_fingerprint(root,vfs,ready)!=sig: return result
        result["result"]="crc_match" if crc_combine(combined,crc,logical)==files[-1]["file_crc32"] else "crc_mismatch"
        return result
    except InterruptedError: raise
    except Exception: return result


def inspect(root, vfs, ready):
    try:
        paths, issues = volume_paths(root, vfs, ready)
    except InterruptedError:
        raise
    except Exception:
        paths, issues = [], ["parent_listing_failed"]
    volumes=[]
    byte_budget=32*1024*1024
    header_budget=16384
    for path, name in paths:
        gate(ready)
        try:
            v=parse_volume(path,name,vfs,ready,min(2*1024*1024,byte_budget),min(4096,header_budget))
        except InterruptedError:
            raise
        except Exception:
            v={"headers":[],"issues":["physical_file_read_failed"],"bytes_read":0}
        volumes.append(v)
        # One unsupported signature suffices; no RAR5 data is interpreted.
        if len(volumes)==1 and v.get("format") in ("RAR5","unknown_or_SFX"):
            issues.append("remaining_volumes_not_parsed")
            break
        # Absolute bound even on pathological multi-file archives.
        byte_budget-=v["bytes_read"]
        header_budget-=len(v["headers"])
        if byte_budget<=7 or header_budget<=0:
            issues.append("archive_diagnostic_budget_reached")
            break
    pattern, detail=summarize(volumes,issues,len(paths))
    detail["volume_count_discovered"]=len(paths)
    # Only complete, CRC-checked RAR4 header walks with a finished last
    # volume qualify for automatic exclusion. All ambiguous cases stay targets.
    classification=None
    files=[h for v in volumes for h in v["headers"] if h["type"]=="file" and "packed_size" in h]
    main=[h for v in volumes for h in v["headers"] if h["type"]=="main" and "volume" in h]
    ends=[h for v in volumes[-1:] for h in v["headers"] if h["type"]=="end" and "next_volume" in h]
    complete=(bool(paths) and len(paths)==len(volumes) and not issues and
              pattern["formats"]==["RAR1.5-4.x"] and
              not (set(pattern["issues"])-{"physical_EOF_without_end_header"}) and
              len(main)==len(paths) and bool(files) and not files[0]["split_before"] and
              not files[-1]["split_after"] and not any(h["next_volume"] for h in ends))
    if complete:
        if any(not h["stored"] for h in files): classification="compressed"
        elif len(paths)==1 and not main[0]["volume"] and all(not h["split_before"] and not h["split_after"] for h in files):
            classification="single_volume"
        elif not any(h["solid"] or h["encrypted_headers"] or not h["volume"] for h in main):
            proof=check_stored_tail(root,paths,volumes,files,vfs,ready)
            if proof:
                detail["stored_tail_check"]=proof
                if proof["result"]=="crc_match":
                    classification="stored_tail_crc_match"
    if classification:
        sig=fingerprint([(v.get("name",""),v.get("size",0),v.get("mtime",0)) for v in volumes])
        if sig:
            detail["exclusion"]={"kind":classification,"fingerprint":sig}
            if classification=="stored_tail_crc_match":
                detail["exclusion"]["tail_check"]=detail["stored_tail_check"]
    return pattern, detail


class Groups:
    def __init__(self):
        self.groups={}
        self.rows=[]
    def add(self, archive_id, pattern, detail):
        key=hashlib.sha256(json.dumps(pattern,sort_keys=True).encode()).hexdigest()[:20]
        group=self.groups.setdefault(key,{"id":key,"count":0,"pattern":pattern,
                                          "representative_archive_id":archive_id,
                                          "representative":detail})
        group["count"]+=1
        self.rows.append(dict({"archive_id":archive_id,"pattern_id":key},
                              **{k:v for k,v in detail.items() if k!="example_volumes"}))
    def report(self):
        return {"diagnosed":len(self.rows),"groups":sorted(self.groups.values(),key=lambda g:(-g["count"],g["id"])),
                "archives":self.rows}
