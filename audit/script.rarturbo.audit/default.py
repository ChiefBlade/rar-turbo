# SPDX-License-Identifier: GPL-2.0-or-later
"""Manual coverage, targeted index retry and physical header diagnosis."""
import collections
import datetime
import hashlib
import json
import os
import re
import time
from urllib.parse import unquote
from cacheprobe import CacheProbe, cache_name, record_digest, MAX_BYTES
from indexer import archive_root, LIBRARIES, PAGE_SIZE, prewarm
from publisher import identity, filename, mapped_root, Publisher
from headers import Groups, inspect, current_fingerprint
from contextlib import contextmanager


def basename(s):
    return s.replace("\\", "/").rstrip("/").rsplit("/", 1)[-1]


def collect(rpc, ready):
    roots = {}
    counts = collections.Counter()
    other_short = []
    for method, key in LIBRARIES:
        start = 0
        while ready():
            response = json.loads(rpc(json.dumps({
                "jsonrpc": "2.0", "id": 1, "method": method,
                "params": {"properties": ["file", "runtime"],
                           "limits": {"start": start, "end": start + PAGE_SIZE},
                           "sort": {"method": "file", "order": "ascending"}}
            })))
            result = response.get("result")
            if not isinstance(result, dict):
                raise ValueError("RPC failed")
            items = result.get(key, [])
            limits = result.get("limits", {})
            end, total = limits.get("end"), limits.get("total")
            if (not isinstance(items, list) or type(end) is not int or
                    type(total) is not int or end < start or end > total or
                    end-start != len(items)):
                raise ValueError("Invalid RPC page")
            for item in items:
                path = item.get("file")
                root = archive_root(path)
                counts["library_items"] += 1
                seconds = item.get("runtime")
                short = type(seconds) is int and 0 < seconds <= 120
                if not root:
                    counts["outside_rar_discovery"] += 1
                    if short:
                        other_short.append({"type": key, "seconds": seconds,
                                            "file": basename(path) if isinstance(path, str) and "://" not in path else None})
                    continue
                member = unquote(path[len(root):])
                row = {"type": key, "member": basename(member),
                       "seconds": seconds if type(seconds) is int else None,
                       "sample_name": bool(re.search(r"(^|[\W_])samples?([\W_]|$)", member, re.I)),
                       "nested_member": "/" in member or "\\" in member,
                       "short": short}
                roots.setdefault(root, []).append(row)
                counts["rar_library_items"] += 1
            if end >= total:
                break
            if end <= start:
                raise ValueError("RPC pagination stalled")
            start = end
        else:
            raise InterruptedError()
    return roots, counts, other_short


def read_retry(path):
    try:
        with open(path, "rb") as f:
            data = json.loads(f.read(4*1024*1024+1))
        if data.get("schema") == 1 and isinstance(data.get("entries"), dict):
            return data
    except Exception:
        pass
    return {}


def archive_id(root):
    # Report identifier only: no reversible raw URL or credentials.
    return hashlib.sha256(root.encode("utf-8")).hexdigest()


def shared_snapshot(root, media, folder):
    if not media or not folder:
        return ("not_configured", None)
    try:
        key = identity(unquote(root[6:].partition("/")[0], errors="strict"), media)
    except Exception:
        return ("unmapped", None)
    try:
        _, archive = cache_name(root)
        prefix = b"RTS1\n" + key + b"\n"
        with open(os.path.join(folder, filename(key)), "rb") as f:
            data = f.read(MAX_BYTES+len(prefix)+1)
        digest = record_digest(data[len(prefix):], archive) if data.startswith(prefix) else None
        return ("valid", digest) if digest else ("invalid", None)
    except FileNotFoundError:
        return ("missing", None)
    except Exception:
        return ("unknown", None)


def snapshot(root, probe, media, folder):
    return probe.snapshot(root), shared_snapshot(root, media, folder)


def inventory(roots, probe, media, folder, ready, tick):
    states = {}
    for i, root in enumerate(roots):
        if not ready():
            raise InterruptedError()
        if i % 100 == 0:
            tick(i)
        states[root] = snapshot(root, probe, media, folder)
    return states


SUBTITLE_EXTENSIONS={".srt",".ass",".ssa",".sub",".idx",".vtt",".sup",".smi",".sami"}
def library_exclusion(items):
    return "library_subtitle_reference" if items and all(os.path.splitext(item["member"])[1].lower() in SUBTITLE_EXTENSIONS for item in items) else None

def read_exclusions(path,version):
    try:
        with open(path,"rb") as f: data=json.loads(f.read(4*1024*1024+1))
        if data.get("schema")==1 and data.get("native_version")==version and isinstance(data.get("entries"),dict):
            return {k:v for k,v in data["entries"].items()
                    if isinstance(v,dict) and v.get("kind") in ("compressed","single_volume")
                    and isinstance(v.get("fingerprint"),str)}
    except Exception:
        pass
    return {}

def save_exclusions(path,version,entries):
    tmp=path+".tmp"
    with open(tmp,"w",encoding="utf-8") as f:
        json.dump({"schema":1,"native_version":version,"entries":entries},f,separators=(",",":"))
    os.replace(tmp,path)

def coverage(roots, base_counts, states, retry, version, classifications=None):
    counts = collections.Counter(base_counts)
    classifications=classifications or {}
    now = time.time()
    retry_entries = retry.get("entries", {}) if retry.get("namespace") == version else {}
    exceptions, short_indexed = [], []
    for root, items in roots.items():
        local_pair, shared_pair = states[root]
        local, shared = local_pair[0], shared_pair[0]
        counts["local_"+local] += 1
        counts["shared_"+shared] += 1
        counts["pair_"+local+"_"+shared] += 1
        different = local == shared == "valid" and local_pair[1] != shared_pair[1]
        if different:
            counts["valid_pair_different_payload"] += 1
        flags = sorted({f for item in items for f in ("sample_name", "short", "nested_member") if item[f]})
        if len(items) > 1:
            flags.append("multiple_library_refs")
        for flag in flags:
            counts[local+"_"+flag] += 1
        reason = None
        entry = retry_entries.get(hashlib.sha256(unquote(root).encode("utf-8")).hexdigest())
        if (isinstance(entry, list) and len(entry) == 2 and
            entry[0] in ("no_matching_record", "empty_or_failed", "unconfirmed") and
            type(entry[1]) in (int, float)):
            reason = {"outcome": entry[0], "still_deferred": entry[1] > now}
            counts["retry_"+entry[0]] += 1
        row = {"archive_id": archive_id(root),
               "archive": basename(unquote(root[6:].partition("/")[0])),
               "local": local, "shared": shared, "retry": reason,
               "flags": flags, "library_items": items}
        if different:
            row["valid_pair_different_payload"] = True
        if local != "valid" or shared != "valid" or different:
            classification=library_exclusion(items) or classifications.get(root) or "unresolved"
            row["classification"]=classification
            counts["classification_"+classification]+=1
            exceptions.append(row)
        elif "short" in flags or "sample_name" in flags:
            short_indexed.append(row)
    counts["unique_rar_roots"] = len(roots)
    for side in ("local","shared"):
        for status in ("valid","missing","invalid","unknown"):
            counts.setdefault(side+"_"+status,0)
    return dict(counts), exceptions, short_indexed


def local_needed(state):
    return state[0][0] in ("missing","invalid")


def shared_needed(state):
    return state[1][0] in ("missing","invalid")


def targets(states, mode, can_publish):
    # Never attempt unknown observations; never list an already-valid local
    # index; keep valid but diverging pairs visible instead of overwriting them.
    return [root for root,state in states.items()
            if (local_needed(state) and (mode!="diagnose" or state[1][0]!="valid")) or (mode!="diagnose" and can_publish and
                                      state[0][0]=="valid" and shared_needed(state))]


def process(selected, states, *, mode, probe, media, folder, vfs, rpc, ready,
            pause, progress, publisher, classifications=None, exclusions=None):
    """Update only selected observations; preserve partial progress on cancel."""
    classifications=classifications if classifications is not None else {}
    exclusions=exclusions if exclusions is not None else {}
    stats=collections.Counter()
    groups=Groups()
    outcomes=[]
    total=len(selected)
    started=time.monotonic()
    t_index=t_header=0.0
    for i, root in enumerate(selected):
        if not ready():
            break
        archive_started=time.monotonic()
        progress(i,total,"Indexing" if mode!="diagnose" else "Diagnosing")
        states[root]=snapshot(root,probe,media,folder)
        old=states[root]
        row={"archive_id":archive_id(root), "archive":basename(unquote(root[6:].partition("/")[0])),
             "before_local":old[0][0], "before_shared":old[1][0]}
        stats["selected_started"]+=1
        if mode!="diagnose":
            t=time.monotonic()
            if local_needed(old):
                one=prewarm(rpc,vfs.listdir,ready,lambda:True,probe=probe,
                            skip_existing=True,roots=[root])
                stats.update(one)
                row["indexing"]={k:v for k,v in one.items() if v}
                states[root]=snapshot(root,probe,media,folder)
            else:
                stats["no_listing_needed"]+=1
            if (publisher is not None and ready() and states[root][0][0]=="valid"
                    and shared_needed(states[root])):
                old_counts=dict(publisher.counts)
                publisher(root)
                row["publication"]=next((k for k,v in publisher.counts.items() if v>old_counts[k]),"unknown")
                states[root]=snapshot(root,probe,media,folder)
            t_index+=time.monotonic()-t
        if mode in ("retry_diagnose","diagnose") and local_needed(states[root]) and states[root][1][0]!="valid" and ready():
            progress(i,total,"Reading headers")
            t=time.monotonic()
            try:
                pattern,detail=inspect(root,vfs,ready)
                groups.add(archive_id(root),pattern,detail)
                row["diagnosed"]=True
                if detail.get("exclusion"):
                    known=detail["exclusion"]
                    exclusions[archive_id(root)]=known
                    classifications[root]=known["kind"]
                    row["classification"]=known["kind"]
                else:
                    exclusions.pop(archive_id(root),None)
                    classifications.pop(root,None)
            except InterruptedError:
                row["diagnostic_interrupted"]=True
            t_header+=time.monotonic()-t
        if mode in ("retry_diagnose","diagnose") and local_needed(states[root]) and states[root][1][0]=="valid":
            stats["diagnosis_skipped_shared_valid"]+=1
        row.update(after_local=states[root][0][0],after_shared=states[root][1][0],
                   seconds=round(time.monotonic()-archive_started,3))
        if (old[0][0]!="valid" and states[root][0][0]=="valid"):
            stats["local_recovered"]+=1
            exclusions.pop(archive_id(root),None)
            classifications.pop(root,None)
        if (old[1][0]!="valid" and states[root][1][0]=="valid"):
            stats["shared_recovered"]+=1
        outcomes.append(row)
        # No worker's two-second test delay; still yield between archive jobs.
        if not ready() or row.get("diagnostic_interrupted"):
            break
        stats["selected_completed"]+=1
        if not pause():
            break
    for key in ("selected_started","selected_completed","attempted","listed","empty_or_failed",
                "created","updated","existing","no_matching_record","unconfirmed","skipped_existing",
                "no_listing_needed","local_recovered","shared_recovered"):
        stats.setdefault(key,0)
    return {"selected":total,"complete":stats["selected_completed"]==total,
            "counts":dict(stats),"publication":dict(publisher.counts) if publisher else None,
            "outcomes":outcomes,"diagnosis":groups.report(),
            "timings":{"targeted_seconds":round(time.monotonic()-started,3),
                       "index_and_publish_seconds":round(t_index,3),
                       "header_seconds":round(t_header,3)}}


@contextmanager
def run_lock(folder):
    # OS advisory lock released on process or Kodi crash. File contains no data
    # beyond its lock byte; leave it in place to avoid unlink/recreate races.
    with open(os.path.join(folder,"audit-manual.lock"),"a+b") as f:
        f.seek(0,os.SEEK_END)
        if f.tell()==0:
            f.write(b"0")
            f.flush()
        f.seek(0)
        if os.name=="nt":
            import msvcrt
            msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
            try:
                yield
            finally:
                f.seek(0)
                msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)
        else:
            import fcntl
            fcntl.flock(f.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
            try:
                yield
            finally:
                fcntl.flock(f.fileno(),fcntl.LOCK_UN)


class UserError(Exception):
    pass


def main():
    import xbmc
    import xbmcaddon
    import xbmcgui
    import xbmcvfs
    monitor=xbmc.Monitor()
    ui=xbmcgui.Dialog()
    title="RAR Turbo - Index Audit"
    choice=ui.select(title,["Retry missing indexes + diagnose remaining (recommended)",
                           "Audit only (no media access)",
                           "Retry missing indexes only",
                           "Diagnose missing local indexes only (header read)",
                           "Force retry all missing + diagnose (include exclusions)"])
    if choice<0:
        return
    mode=("retry_diagnose","audit","retry","diagnose","retry_diagnose")[choice]
    force=choice==4
    dialog=xbmcgui.DialogProgress()
    open_dialog=False
    def ready():
        return not monitor.abortRequested() and not (open_dialog and dialog.iscanceled())
    try:
        native=xbmcaddon.Addon("vfs.rar.turbo")
        profile=xbmcvfs.translatePath(native.getAddonInfo("profile"))
        local=os.path.join(profile,"rarturbo-index")
        if not os.path.isdir(local):
            raise UserError("Local RAR Turbo index folder not found.")
        version=native.getAddonInfo("version")
        media,shared=None,None
        configured=native.getSettingString("rarturbo_preindex_publish_media")
        folder=native.getSettingString("rarturbo_preindex_publish_folder")
        publish_enabled=native.getSettingBool("rarturbo_preindex_publish_shared")
        try:
            if configured and os.path.isabs(folder) and os.path.isdir(folder) and not folder.startswith(("//","\\\\")):
                media,shared=mapped_root(configured),folder
        except Exception:
            pass
        player=xbmc.Player()
        def safe():
            return (ready() and native.getSettingBool("rarturbo_enabled") and
                    not native.getSettingBool("rarturbo_preindex_enabled") and
                    xbmc.getCondVisibility("System.AddonIsEnabled(vfs.rar.turbo)") and
                    not xbmc.getCondVisibility("System.AddonIsEnabled(vfs.rar)") and
                    not xbmc.getCondVisibility("System.AddonIsEnabled(service.rarturbo.preindex)") and
                    not player.isPlaying() and not xbmc.getCondVisibility("Library.IsScanningVideo"))
        if mode!="audit" and not safe():
            raise UserError("Enable Turbo only. Disable background preindexing and any separate preindex service, stop playback/scans and restart Kodi before retrying.")
        if mode in ("retry","retry_diagnose") and publish_enabled and not shared:
            raise UserError("Publishing enabled but mapping/output folder is invalid. Check Preindex publishing settings.")
        probe=CacheProbe(local)
        publisher=None
        if mode in ("retry","retry_diagnose") and publish_enabled:
            def publishing_active():
                return (safe() and native.getSettingBool("rarturbo_preindex_publish_shared") and
                        native.getSettingString("rarturbo_preindex_publish_media")==configured and
                        native.getSettingString("rarturbo_preindex_publish_folder")==folder)
            publisher=Publisher(probe,media,shared,xbmcvfs.Stat,publishing_active)
        with run_lock(profile):
            dialog.create(title,"Reading Kodi library...")
            open_dialog=True
            start=time.monotonic()
            retry=read_retry(os.path.join(profile,"retry-turbo-v1.json"))
            roots,base_counts,other_short=collect(xbmc.executeJSONRPC,ready)
            discovery_time=time.monotonic()-start
            t=time.monotonic()
            states=inventory(roots,probe,media,shared,ready,
                             lambda n:dialog.update(int(100*n/max(len(roots),1)),"Checking existing index files..."))
            exclusion_path=os.path.join(profile,"audit-exclusions-v1.json")
            exclusions=read_exclusions(exclusion_path,version)
            classifications={}
            before,exceptions,shorts=coverage(roots,base_counts,states,retry,version)
            inventory_time=time.monotonic()-t
            job=None
            candidate_count=0
            limit=None
            if mode!="audit":
                candidates=targets(states,mode,publisher is not None)
                skipped=set()
                if not force and mode!="diagnose":
                    for i,root in enumerate(candidates):
                        if not safe(): raise InterruptedError()
                        if not local_needed(states[root]) or states[root][1][0]=="valid": continue
                        if library_exclusion(roots[root]):
                            skipped.add(root)
                            continue
                        known=exclusions.get(archive_id(root))
                        if known:
                            dialog.update(int(100*i/max(len(candidates),1)),"Checking known exclusions...")
                            if current_fingerprint(root,xbmcvfs,safe)==known["fingerprint"]:
                                skipped.add(root)
                                classifications[root]=known["kind"]
                            else:
                                exclusions.pop(archive_id(root),None)
                    candidates=[r for r in candidates if r not in skipped]
                dialog.close()
                open_dialog=False
                candidate_count=len(candidates)
                if candidate_count:
                    sizes=[None]+[n for n in (25,100) if n<candidate_count]
                    pick=ui.select(title,["All %d targets"%candidate_count]+
                                   ["First %d targets%s"%(n," (quick test)" if n==25 else "") for n in sizes[1:]])
                    if pick<0:
                        return
                    limit=sizes[pick]
                selected=candidates if limit is None else candidates[:limit]
                if not safe():
                    raise UserError("Kodi is busy or settings changed. No targeted work started.")
                dialog.create(title,"Starting targeted work...")
                open_dialog=True
                job=process(selected,states,mode=mode,probe=probe,media=media,folder=shared,
                            vfs=xbmcvfs,rpc=xbmc.executeJSONRPC,ready=safe,
                            pause=lambda:not monitor.waitForAbort(0.1) and safe(),publisher=publisher,
                            progress=lambda i,n,stage:dialog.update(int(100*i/max(n,1)),f"{stage}: {i+1}/{n}"),
                            classifications=classifications,exclusions=exclusions)
                # Keep only completed physical observations for this version.
                save_exclusions(exclusion_path,version,exclusions)
                after,exceptions,shorts=coverage(roots,base_counts,states,retry,version,classifications)
            else:
                after=before
            remaining=targets(states,mode,publisher is not None)
            excluded=[r for r in remaining if local_needed(states[r]) and states[r][1][0]!="valid"
                      and (library_exclusion(roots[r]) or classifications.get(r))]
            excluded_set=set(excluded)
            unresolved=[r for r in remaining if r not in excluded_set]
            result={"schema":3,"audit_version":"0.4.0","native_version":version,"mode":mode,
                    "force_retry":force,"intentional_exclusions":len(excluded),
                    "skipped_known_exclusions":len(skipped) if mode!="audit" else 0,
                    "unresolved_targets":len(unresolved) if mode!="audit" else None,
                    "complete":job is None or job["complete"],"shared_checked":bool(shared),
                    "publish_enabled":publish_enabled,"counts":after,
                    "before_counts":before,
                    "coverage_delta":{k:after.get(k,0)-before.get(k,0) for k in sorted(set(before)|set(after))
                                      if after.get(k,0)!=before.get(k,0)},
                    "exceptions":exceptions,"short_or_sample_indexed":shorts,
                    "other_short_library_items":other_short,
                    "target_candidates":candidate_count,"batch_limit":limit,"remaining_targets":len(unresolved) if mode!="audit" else None,
                    "targeted":job,
                    "timings":{"discovery_seconds":round(discovery_time,3),
                               "inventory_seconds":round(inventory_time,3),
                               "elapsed_seconds":round(time.monotonic()-start,3)},
                    "note":"Index identity/integrity observations, not live validity. Coverage after retry uses refreshed selected roots; untouched roots retain baseline observations. Runtime is library metadata. Explicit retry ignores deferred journal without changing it. A valid shared index suppresses header diagnosis of a missing local cache. Header patterns are clues, not proven decoder rejection reasons; no payload hashes. Subtitle-only is based on library references, not physical contents. Known physical exclusions skip manual retries only after checking all volume names/sizes/mtimes for this native version; force retry bypasses them. RAR5 and unsupported signatures are not parsed."}
            name="RAR-Turbo-Audit-"+datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f")+".json"
            output=os.path.join(xbmcvfs.translatePath("special://profile/"),name)
            with open(output,"x",encoding="utf-8") as f:
                json.dump(result,f,ensure_ascii=True,separators=(",",":"))
            dialog.close()
            open_dialog=False
            if not monitor.abortRequested():
                message=("Report saved in Profile directory:\n"+name+
                         "\nLocal valid: %d / %d"%(after.get("local_valid",0),len(roots)))
                if shared:
                    message+="\nShared valid: %d / %d"%(after.get("shared_valid",0),len(roots))
                if job:
                    c=job["counts"]
                    message+=("\nAttempted: %d. Local recovered: %d. Shared recovered: %d.\nDiagnosed: %d. Remaining targets: %d."%
                              (c["attempted"],c["local_recovered"],c["shared_recovered"],job["diagnosis"]["diagnosed"],len(unresolved)))
                    message+="\nExcluded: %d. Skipped this run: %d."%(len(excluded),len(skipped))
                    if not job["complete"]:
                        message+="\nStopped early. Partial report saved."
                ui.ok(title,message)
    except InterruptedError:
        pass
    except UserError as e:
        if open_dialog:
            dialog.close()
            open_dialog=False
        ui.ok(title,str(e))
    except Exception as e:
        # Never log authenticated paths or filesystem exception messages.
        xbmc.log("RAR Turbo Audit: "+type(e).__name__,xbmc.LOGERROR)
        if open_dialog:
            dialog.close()
            open_dialog=False
        ui.ok(title,"Audit stopped. See Kodi log. A targeted run may already have created or published index files.")
    finally:
        if open_dialog:
            dialog.close()


if __name__=="__main__":
    main()
