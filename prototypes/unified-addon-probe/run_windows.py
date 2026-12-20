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

def run(root, native_zip, mode, report):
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
        result = fixture / "result.json"
        result.unlink(missing_ok=True)
        (fixture / "fixture.json").write_text(json.dumps({"schema": 1, "mode": mode, "phase": phase}), encoding="utf-8")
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
    a = p.parse_args()
    run(a.root.resolve(), (a.installer.resolve(), a.addon.resolve()), a.mode, a.report.resolve())
