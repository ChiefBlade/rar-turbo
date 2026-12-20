# SPDX-License-Identifier: GPL-2.0-or-later
"""Explicit, offline settings migration before a hybrid package installation."""
import argparse
import csv
from datetime import datetime, timezone
import os
from pathlib import Path
import subprocess
import sys

import migration as m

LEGACY = "service.rarturbo.preindex"
NATIVE_IDS = ("vfs.rar.turbo", "vfs.rar")


def require_stopped(offline_copy):
    if offline_copy:
        return  # The operator explicitly confirms this is a detached copy.
    m.require(os.name == "nt", "Use --offline-copy with a detached profile on a non-Windows host.")
    result = subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True,
                            text=True, errors="replace", check=True, timeout=15)
    rows = list(csv.reader(result.stdout.splitlines()))
    m.require(rows and all(len(row) >= 5 for row in rows), "Could not verify running processes.")
    m.require(not any(row[0].casefold() == "kodi.exe" for row in rows), "Close Kodi completely first.")


def profiles(userdata, native_id):
    userdata = Path(userdata).resolve(strict=True)
    data = userdata / "addon_data"
    native, legacy = data / native_id, data / LEGACY
    for p in (data, native, legacy):
        m.require(p.is_dir() and p.resolve() == p, "Missing or redirected profile directory: " + p.name)
    for p in (native / "settings.xml", legacy / "settings.xml", legacy / "retry-turbo-v1.json"):
        if p.exists() or p.is_symlink():
            m.require(p.is_file() and p.resolve() == p, "Not a regular profile file: " + p.name)
    return userdata, native, legacy


def prepare(args, confirm=input, output=print):
    m.require(args.native_id != "vfs.rar" or args.offline_copy,
              "For iOS, use a detached copy of the exact test-app userdata only (--offline-copy).")
    require_stopped(args.offline_copy)
    userdata, native, legacy = profiles(args.userdata, args.native_id)
    backup = (Path(args.backup).resolve() if args.backup else userdata.parent /
              ("RAR-Turbo-backup-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")))
    m.require(userdata not in (backup, *backup.parents), "Backup must be outside userdata.")
    m.require(not backup.exists() and backup.parent.is_dir(), "Backup path must be new, with an existing parent.")
    approved = m.plan(native, legacy, args.source_version, args.target_version)
    output("Migration: " + args.source_version + " -> " + args.target_version)
    output("Native ID: " + args.native_id + "; backup: " + str(backup))
    output("Native settings and indexes retained. Legacy settings and retry journal retained.")
    output("Integrated worker, full-library scan and publishing remain OFF.")
    output("Only settings migrate; this does not install or remove any addon.")
    if args.preview:
        output("Preview only: nothing written.")
        return False
    output("Before continuing: disable legacy Preindex in Kodi, close Kodi completely,")
    output("and keep an independent backup of the profile and old installation packages.")
    if args.offline_copy:
        output("Confirm this is a detached copy, not a live or synced profile.")
    if confirm("Type MIGRERA to explicitly confirm, or Enter to cancel: ").strip() != "MIGRERA":
        output("Cancelled: nothing written.")
        return False
    require_stopped(args.offline_copy)
    m.apply(native, legacy, backup, approved)
    output("Settings migration complete. Backup saved. Install the matching hybrid package before opening Kodi.")
    return True


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--userdata", required=True, help="Exact Kodi userdata directory (offline copy for iOS)")
    p.add_argument("--native-id", choices=NATIVE_IDS, default=NATIVE_IDS[0])
    p.add_argument("--source-version", required=True, help="Old package/build version (operator supplied)")
    p.add_argument("--target-version", required=True, help="New hybrid package/build version (operator supplied)")
    p.add_argument("--backup", help="New backup directory outside userdata (default: timestamped sibling)")
    p.add_argument("--offline-copy", action="store_true", help="Explicitly use a detached, non-live profile copy")
    p.add_argument("--preview", action="store_true", help="Preview only; never write files")
    try:
        prepare(p.parse_args())
    except (ValueError, OSError, subprocess.SubprocessError, EOFError) as err:
        print("Stopped: " + str(err), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
