# SPDX-License-Identifier: GPL-2.0-or-later
"""Private local control/state files. No URLs or credentials."""
import contextlib
import json
import math
import os
import tempfile
import time
import uuid

PREFIX = "rarturbo_preindex_"
COMMAND_FILE = "preindex-command-v1.json"
STATE_FILE = "preindex-state-v1.json"
LOCK = "audit-manual.lock"
ACTIONS = ("start", "verify", "cancel")
INTERVALS = range(1,169)
VERSION = "22.0.5.21"
ENGINE = "22.0.5.18"  # same native/index validators (.19–.21 only change Python/service UI)


def engine_version(version):
    return ENGINE if version in (ENGINE, "22.0.5.19", "22.0.5.20", VERSION) else str(version)


def read(folder, name):
    try:
        with open(os.path.join(folder, name), "rb") as f:
            value = json.loads(f.read(4*1024*1024+1))
        if isinstance(value, dict) and value.get("schema") == 1:
            return value
    except (OSError, ValueError, TypeError):
        pass
    return {}


def write(folder, name, data):
    os.makedirs(folder, exist_ok=True)
    fd, temp = tempfile.mkstemp(prefix=".preindex-", dir=folder)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(dict(data, schema=1), f, separators=(",", ":"), allow_nan=False)
        destination=os.path.join(folder,name)
        for attempt in range(5):
            try:
                os.replace(temp,destination)
                break
            except PermissionError:
                if os.name!="nt" or attempt==4: raise
                time.sleep(0.02*(attempt+1))
    finally:
        try: os.unlink(temp)
        except FileNotFoundError: pass


def command(folder, action):
    if action not in ACTIONS: raise ValueError("Invalid request")
    data = {"id":uuid.uuid4().hex, "action":action, "requested":time.time()}
    write(folder, COMMAND_FILE, data)
    return data


def pending(folder, acknowledged):
    val=read(folder, COMMAND_FILE)
    if (isinstance(val.get("id"),str) and len(val["id"])==32 and
            val["id"]!=acknowledged and val.get("action") in ACTIONS):
        return val
    return None


def interval(value):
    return value if type(value) is int and value in INTERVALS else 24


def deadline(state, hours, now):
    """Only complete/canceled passes reset interval; failures retry in 15 min."""
    end=state.get("finished")
    if type(end) not in (int,float) or not math.isfinite(end) or end<=0 or end>now:
        return now
    return end + (900 if state.get("result") in ("failed","interrupted") else 3600*interval(hours))


@contextlib.contextmanager
def run_lock(folder):
    os.makedirs(folder,exist_ok=True)
    # SAME advisory lock as Index Audit; never unlink this file.
    with open(os.path.join(folder,LOCK),"a+b") as f:
        f.seek(0,os.SEEK_END)
        if f.tell()==0:
            f.write(b"0"); f.flush()
        f.seek(0)
        if os.name=="nt":
            import msvcrt
            msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
            try: yield
            finally:
                f.seek(0); msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)
        else:
            import fcntl
            fcntl.flock(f.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
            try: yield
            finally: fcntl.flock(f.fileno(),fcntl.LOCK_UN)
