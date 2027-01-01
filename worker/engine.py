# SPDX-License-Identifier: GPL-2.0-or-later
"""Incremental discovery, serial prewarm, optional full endpoint verification."""
import collections
import json
import os
import stat as statlib
from urllib.parse import unquote
from cacheprobe import cache_name, classify
from indexer import archive_root, LIBRARIES, PAGE_SIZE
from incremental import endpoint_match
from publisher import identity, filename
from headers import current_fingerprint, inspect
from exclusions import archive_id, subtitle


def discover(rpc, ready, report=None):
    # Group ALL references before deciding a root is subtitle-only.
    roots={}
    entries=0
    for ordinal,(method,key) in enumerate(LIBRARIES):
        start=0
        while ready():
            response=json.loads(rpc(json.dumps({"jsonrpc":"2.0","id":1,"method":method,
                "params":{"properties":["file"],"limits":{"start":start,"end":start+PAGE_SIZE},
                "sort":{"method":"file","order":"ascending"}}})))
            result=response.get("result")
            if not isinstance(result,dict): raise ValueError("Library query failed")
            items=result.get(key,[]); limits=result.get("limits",{})
            end,total=limits.get("end"),limits.get("total")
            if (not isinstance(items,list) or type(end) is not int or type(total) is not int
                    or end<start or end>total or end-start!=len(items)):
                raise ValueError("Invalid page")
            for item in items:
                path=item.get("file"); root=archive_root(path)
                if root:
                    member=unquote(path[len(root):])
                    roots[root]=roots.get(root,False) or not subtitle(member)
            entries+=len(items)
            if report is not None:
                report({"entries":entries,"archives":len(roots),
                        "libraries_done":ordinal+int(end>=total),"libraries_total":len(LIBRARIES)})
            if end>=total: break
            if end<=start: raise ValueError("Pagination stalled")
            start=end
        else: raise InterruptedError()
    return roots


def record_stat(probe,root):
    """Fast local existence observation, NOT a valid index or fresh source."""
    if not probe.path: return ("unknown",None)
    try:
        name,_=cache_name(root)
        value=os.stat(os.path.join(probe.path,name))
        if not statlib.S_ISREG(value.st_mode): return ("unknown",None)
        if value.st_size<=0 or value.st_size>4*1024*1024: return ("invalid",None)
        return ("present",value)
    except FileNotFoundError: return ("missing",None)
    except Exception: return ("unknown",None)


def needs_publish(publisher, root, local):
    # Avoid reading or stat'ing 10k media archives every scheduler interval.
    # This is a local metadata hint only. Actual Publisher revalidates sources.
    if publisher is None: return False
    try:
        key=identity(unquote(root[6:].partition("/")[0],errors="strict"),publisher.media)
        remote=os.stat(os.path.join(publisher.folder,filename(key)))
        return (not statlib.S_ISREG(remote.st_mode) or remote.st_size<=0 or
                local is None or local.st_mtime_ns>remote.st_mtime_ns)
    except FileNotFoundError: return True
    except Exception: return False


def run(roots,probe,vfs,ready,wait,retry,exclusions,publisher,verify,progress):
    stats=collections.Counter(dict(total=len(roots),checked=0,existing_unchecked=0,endpoint_unchanged=0,
        attempted=0,created=0,updated=0,existing=0,no_matching_record=0,unconfirmed=0,
        empty_or_failed=0,subtitle_references=0,excluded_compressed=0,excluded_single_volume=0,
        excluded_stored_tail_crc_match=0,deferred=0,unknown=0,diagnosed=0,tail_crc_match=0))
    def visit(root,video):
        kind,local=record_stat(probe,root)
        if not video and kind!="present":
            stats["subtitle_references"]+=1
            return
        if kind=="unknown":
            stats["unknown"]+=1
            return
        if kind=="present" and not verify:
            stats["existing_unchecked"]+=1
            if needs_publish(publisher,root,local):
                if not ready(): raise InterruptedError()
                publisher(root)
            return
        before=probe.snapshot(root)
        if not video and before[0]!="valid":
            stats["subtitle_references"]+=1
            return
        if before[0]=="unknown":
            stats["unknown"]+=1
            return
        if before[0]=="valid" and verify and endpoint_match(probe,root,vfs.Stat,ready) is True:
            stats["endpoint_unchanged"]+=1
            if publisher is not None and ready(): publisher(root)
            return
        aid=archive_id(root)
        if before[0]!="valid":
            known=exclusions.get(aid)
            if known:
                if current_fingerprint(root,vfs,ready)==known["fingerprint"]:
                    stats["excluded_"+known["kind"]]+=1
                    return
                exclusions.pop(aid,None)
            if retry.deferred(root):
                stats["deferred"]+=1
                return
        if not ready(): raise InterruptedError()
        stats["attempted"]+=1
        try:
            folders,files=vfs.listdir(root)
            listed=bool(folders or files)
        except Exception:
            listed=False
        after=probe.snapshot(root)
        outcome=classify(before,after) if listed else "unconfirmed"
        stats[outcome]+=1
        if not listed: stats["empty_or_failed"]+=1
        retry.observe(root,outcome if listed else "empty_or_failed")
        if outcome in ("created","updated","existing"):
            exclusions.pop(aid,None)
            if publisher is not None and ready(): publisher(root)
        elif after[0] in ("missing","invalid") and ready():
            _,detail=inspect(root,vfs,ready)
            stats["diagnosed"]+=1
            known=detail.get("exclusion")
            if known:
                exclusions[aid]=known
                stats["excluded_"+known["kind"]]+=1
                if known["kind"]=="stored_tail_crc_match": stats["tail_crc_match"]+=1
        if not wait(): raise InterruptedError()
    try:
        for i,(root,video) in enumerate(roots.items()):
            # Local metadata-only work can be done in small batches. Before
            # any actual VFS call, gate immediately (including header reads).
            if i%32==0 and not ready(): raise InterruptedError()
            visit(root,video)
            stats["checked"]+=1
            progress(stats)
    except InterruptedError:
        return dict(stats),False
    return dict(stats),True
