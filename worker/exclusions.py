# SPDX-License-Identifier: GPL-2.0-or-later
"""Shared advisory classification data; never an assertion of payload validity."""
import hashlib
import os
from control import read, write, engine_version

FILE="audit-exclusions-v1.json"
SUBTITLES={".srt",".ass",".ssa",".sub",".idx",".vtt",".sup",".smi",".sami"}
KINDS=("compressed","single_volume","stored_tail_crc_match")


def archive_id(root):
    return hashlib.sha256(root.encode("utf-8")).hexdigest()


def subtitle(member):
    return os.path.splitext(member.replace("\\","/").rstrip("/").rsplit("/",1)[-1])[1].lower() in SUBTITLES


def read_exclusions(folder,version):
    data=read(folder,FILE)
    if engine_version(data.get("native_version"))!=engine_version(version) or not isinstance(data.get("entries"),dict):
        return {}
    return {k:v for k,v in data["entries"].items()
            if isinstance(k,str) and len(k)==64 and isinstance(v,dict) and
            v.get("kind") in KINDS and isinstance(v.get("fingerprint"),str) and len(v["fingerprint"])==64}


def save_exclusions(folder,version,entries):
    write(folder,FILE,{"native_version":engine_version(version),"entries":entries})
