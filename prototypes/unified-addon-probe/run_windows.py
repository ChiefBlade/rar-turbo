# SPDX-License-Identifier: GPL-2.0-or-later
"""Run the integration probe in a new disposable extracted Kodi folder."""
import argparse
import json
import os
from pathlib import Path
import random
import shutil
import subprocess
import sys
import time
import xml.etree.ElementTree as ET

from prepare import prepare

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
    for phase in (1, 2):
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
                if ("RAR Turbo preindex: attempted=0 " in log_text) != (phase == 2):
                    raise RuntimeError("Real worker did not respect disabled/enabled state")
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
