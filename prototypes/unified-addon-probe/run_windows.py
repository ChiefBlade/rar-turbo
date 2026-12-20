# SPDX-License-Identifier: GPL-2.0-or-later
"""Run the integration probe in a new disposable extracted Kodi folder."""
import argparse
import json
import os
from pathlib import Path
import random
import shutil
import sqlite3
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from urllib.parse import quote

from prepare import prepare

def add_disposable_movie(root, fixture, addon_data):
    # This function is ONLY called after graceful shutdown in our fresh
    # marked extraction. Never use direct SQL on a user's real library.
    if not (root / ".rarturbo-disposable-ci").is_file():
        raise ValueError("Not a disposable fixture")
    databases = list((root / "portable_data/userdata/Database").glob("MyVideos*.db"))
    if len(databases) != 1:
        raise RuntimeError("Expected exactly one fresh video database")
    rar_root = "rar://" + quote(str(fixture / "fixture.rar"), safe="") + "/"
    with sqlite3.connect(databases[0]) as db:
        if db.execute("SELECT COUNT(*) FROM movie").fetchone()[0] != 0:
            raise RuntimeError("Test library must be empty")
        path_id = db.execute("INSERT INTO path(strPath) VALUES (?)", (rar_root,)).lastrowid
        file_id = db.execute("INSERT INTO files(idPath,strFilename,playCount) VALUES (?,?,0)",
                             (path_id, "movie.bin")).lastrowid
        movie_id = db.execute("INSERT INTO movie(idFile,c00,c22,c23) VALUES (?,?,?,?)",
                              (file_id, "Synthetic RAR integration test", rar_root, path_id)).lastrowid
        version_id, item_type = db.execute(
            "SELECT id,itemType FROM videoversiontype ORDER BY id LIMIT 1").fetchone()
        db.execute("INSERT INTO videoversion(idFile,idMedia,media_type,itemType,idType) VALUES (?,?,?,?,?)",
                   (file_id, movie_id, "movie", item_type, version_id))
        if db.execute("SELECT COUNT(*) FROM movie_view WHERE idMovie=?", (movie_id,)).fetchone()[0] != 1:
            raise RuntimeError("Fixture not visible in Kodi's movie view")
    # Phase 1 created a test RTI, phase 2 left it unchanged. Remove the
    # sole synthetic index after shutdown to require fresh worker creation.
    rti = list((addon_data / "rarturbo-index").glob("*.rti"))
    if len(rti) != 1:
        raise RuntimeError("Expected exactly one synthetic index")
    rti[0].unlink()


def run(root, native_zip, mode, report, preindex_source=None):
    if root.exists():
        raise ValueError("Refusing to reuse a Kodi test directory")
    # Extract the official installer into a private, fresh directory.
    root.mkdir(parents=True)
    sevenzip = shutil.which("7z") or str(Path(os.environ["ProgramFiles"]) / "7-Zip" / "7z.exe")
    subprocess.run([sevenzip, "x", "-y", str(native_zip[0]), "-o" + str(root)], check=True)
    if not (root / "Kodi.exe").is_file():
        raise RuntimeError("Installer did not extract Kodi.exe at root")
    subprocess.run([sevenzip, "x", "-y", str(native_zip[1]), "-o" + str(root / "addons")], check=True)
    (root / ".rarturbo-disposable-ci").touch()
    prepare(root, mode)
    if preindex_source is not None:
        if mode != "control":
            raise ValueError("Actual worker test uses the external control probe")
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "unified-preindex"))
        from assemble import assemble
        native = root / "addons" / "vfs.rar.turbo"
        original = root / "native-source"
        native.rename(original)
        assemble(original, preindex_source, native)
    profile = root / "portable_data" / "userdata"
    fixture = profile / "rarturbo-integration-probe"
    fixture.mkdir(parents=True)
    addon_data = profile / "addon_data" / "vfs.rar.turbo"
    addon_data.mkdir(parents=True)
    # Initial settings for a genuinely empty portable profile. No user
    # passwords, network locations, SQL setup or old settings copied.
    settings = ET.Element("settings", version="2")
    ET.SubElement(settings, "setting", id="rarturbo_enabled").text = "true"
    ET.SubElement(settings, "setting", id="rarturbo_shared").text = "false"
    ET.ElementTree(settings).write(addon_data / "settings.xml", encoding="utf-8", xml_declaration=True)
    (fixture / "movie.bin").write_bytes(random.Random(22).randbytes(180000))
    maker = Path(__file__).resolve().parents[2] / "tests" / "make_legacy_fixture.py"
    subprocess.run([sys.executable, str(maker), str(fixture / "movie.bin"), str(fixture / "fixture.rar")], check=True)
    report.mkdir(parents=True, exist_ok=True)
    for phase in ((1, 2, 3, 4) if preindex_source is not None else (1, 2)):
        if preindex_source is not None and phase == 2:
            # Offline edit of only the disposable profile after Kodi shut down.
            saved = ET.parse(addon_data / "settings.xml")
            for key, value in (("enabled", "true"), ("full_library", "true"),
                               ("show_progress", "false"), ("idle_delay", "0")):
                setting = saved.getroot().find(f"setting[@id='rarturbo_preindex_{key}']")
                if setting is None:
                    setting = ET.SubElement(saved.getroot(), "setting", id="rarturbo_preindex_" + key)
                setting.attrib.pop("default", None)
                setting.text = value
            saved.write(addon_data / "settings.xml", encoding="utf-8", xml_declaration=True)
        if preindex_source is not None and phase == 3:
            add_disposable_movie(root, fixture, addon_data)
        result = fixture / "result.json"
        result.unlink(missing_ok=True)
        (fixture / "fixture.json").write_text(json.dumps({"schema": 1, "mode": mode, "phase": phase, "real_preindex": preindex_source is not None}), encoding="utf-8")
        proc = subprocess.Popen([str(root / "Kodi.exe"), "-p", "-debug"], cwd=root)
        try:
            deadline = time.monotonic() + 120
            while not result.exists() and proc.poll() is None and time.monotonic() < deadline:
                time.sleep(1)
            if not result.exists():
                raise RuntimeError(f"No probe result in {mode} phase {phase}; Kodi exit={proc.poll()}")
            data = json.loads(result.read_text(encoding="utf-8"))
            (report / f"{mode}-{phase}.json").write_text(json.dumps(data, indent=2), encoding="utf-8")
            print(json.dumps(data), flush=True)
            if not data.get("ok"):
                raise RuntimeError("Probe reported failure")
            proc.wait(timeout=45)
            if proc.returncode != 0:
                raise RuntimeError(f"Kodi exited with {proc.returncode}")
            if preindex_source is not None:
                log_text = (root / "portable_data" / "kodi.log").read_text(encoding="utf-8", errors="replace")
                if "RAR Turbo integrated preindex: service ready" not in log_text:
                    raise RuntimeError("The actual worker did not start")
                passes = [line for line in log_text.splitlines() if "RAR Turbo preindex: attempted=" in line]
                if bool(passes) != (phase != 1):
                    raise RuntimeError("Real worker did not respect disabled/enabled state")
                if phase == 2 and "RAR Turbo preindex: attempted=0 " not in log_text:
                    raise RuntimeError("Empty library pass unexpected")
                if phase in (3, 4):
                    # Kodi itself may generate the index during media-info/
                    # thumbnail startup before the preindex service starts.
                    # Either fresh generation or safe unchanged reuse is valid.
                    if "Library records (not live validation): 1/1. Pending: 0. Deferred: 0. Unknown: 0." not in log_text:
                        raise RuntimeError("Worker did not recognize indexed library archive")
                    if not all("no_matching_record=0" in line and "unconfirmed=0" in line for line in passes):
                        raise RuntimeError("Worker failed native index identity")
                    reused = "endpoint_unchanged=1 endpoint_changed_or_unknown=0" in log_text
                    created = "attempted=1 listed=1 empty_or_failed=0 created=1" in log_text
                    if not reused and not (phase == 3 and created):
                        raise RuntimeError("Worker did not create or safely reuse native RTI")
                    if phase == 4 and not all("attempted=0 " in line for line in passes):
                        raise RuntimeError("Unnecessary reindex on unchanged restart")
                if "RAR Turbo preindex: pass failed" in log_text:
                    raise RuntimeError("Real worker reported a failing pass")
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=10)
            log = root / "portable_data" / "kodi.log"
            if log.is_file():
                shutil.copyfile(log, report / f"{mode}-{phase}.log")

if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--installer", type=Path, required=True)
    p.add_argument("--addon", type=Path, required=True)
    p.add_argument("--mode", choices=("control", "hybrid"), required=True)
    p.add_argument("--report", type=Path, required=True)
    p.add_argument("--preindex-source", type=Path)
    a = p.parse_args()
    run(a.root.resolve(), (a.installer.resolve(), a.addon.resolve()), a.mode, a.report.resolve(), a.preindex_source.resolve() if a.preindex_source else None)
