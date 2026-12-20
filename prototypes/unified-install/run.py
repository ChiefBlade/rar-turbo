# SPDX-License-Identifier: GPL-2.0-or-later
"""Real Kodi repository ZIP installation in a fresh Windows CI extraction."""
import argparse
from functools import partial
import hashlib
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import random
import shutil
import subprocess
import sys
import threading
import time
import xml.etree.ElementTree as ET
import zipfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "unified-preindex"))
from assemble import assemble

TURBO = "vfs.rar.turbo"
LEGACY = "service.rarturbo.preindex"
REPO = "repository.rarturbo.installtest"
CONTROL = "service.rarturbo.installtest"
# Synthetic versions ONLY; not release versions and not shipped to users.
VERSIONS = ("22.0.5.6001", "22.0.5.6002")


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def xml(path, root):
    ET.ElementTree(root).write(path, encoding="utf-8", xml_declaration=True)


def package(source, web, version=None):
    manifest = ET.parse(source / "addon.xml").getroot()
    addon = manifest.attrib["id"]
    if version is not None:
        manifest.set("version", version)
    version = manifest.attrib["version"]
    # Repo metadata path must resolve to the test ZIP, not an upstream path.
    metadata = manifest.find("extension[@point='xbmc.addon.metadata']")
    if metadata is not None:
        for path in metadata.findall("path"):
            metadata.remove(path)
    filename = f"{addon}/{addon}-{version}.zip"
    target = web / filename
    target.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(target, "x", zipfile.ZIP_DEFLATED) as out:
        out.writestr(addon + "/", "")
        for path in sorted(source.rglob("*")):
            if path.is_file() and "__pycache__" not in path.parts:
                name = addon + "/" + path.relative_to(source).as_posix()
                if path == source / "addon.xml":
                    out.writestr(name, ET.tostring(manifest, encoding="utf-8", xml_declaration=True))
                else:
                    out.write(path, name)
    return manifest, target


def publish(web, manifests):
    root = ET.Element("addons")
    root.extend(manifests)
    path = web / "addons.xml"
    tmp = path.with_suffix(".tmp")
    xml(tmp, root)
    os.replace(tmp, path)


def verify_install(root, package_path):
    with zipfile.ZipFile(package_path) as archive:
        files = [info for info in archive.infolist() if not info.is_dir()]
        for info in files:
            actual = root / "portable_data/addons" / info.filename
            require(actual.is_file() and actual.read_bytes() == archive.read(info),
                    "installed package differs: " + info.filename)
    return len(files)


def setup_fixture(root, installer, native_zip, preindex, web, endpoint):
    require(not root.exists(), "refusing to reuse a Kodi directory")
    root.mkdir(parents=True)
    sevenzip = shutil.which("7z") or str(Path(os.environ["ProgramFiles"]) / "7-Zip/7z.exe")
    subprocess.run([sevenzip, "x", "-y", str(installer), "-o" + str(root)], check=True,
                   stdout=subprocess.DEVNULL)
    require((root / "Kodi.exe").is_file(), "installer missing Kodi.exe")
    require(not (root / "portable_data").exists(), "unexpected prior profile")
    require(not (root / "addons" / TURBO).exists(), "Turbo already bundled")
    require(not (root / "addons" / LEGACY).exists(), "legacy already bundled")
    (root / ".rarturbo-disposable-ci").touch()
    native = root / "native-source"
    with zipfile.ZipFile(native_zip) as archive:
        archive.extractall(native)
    hybrid = root / "hybrid-source"
    assemble(native / TURBO, preindex, hybrid)
    first, first_zip = package(hybrid, web, VERSIONS[0])
    second, second_zip = package(hybrid, web, VERSIONS[1])
    legacy, legacy_zip = package(preindex, web)
    publish(web, [first, legacy])

    # The controller and local repo are the only added system fixtures.
    # Neither the Turbo nor legacy target is ever registered/bundled.
    manifest = root / "system/addon-manifest.xml"
    system = ET.parse(manifest).getroot()
    for entry in list(system):
        if entry.text in ("repository.xbmc.org", "service.xbmc.versioncheck"):
            system.remove(entry)  # Keep files; disabled on new disposable profile.
    for addon in (REPO, CONTROL):
        ET.SubElement(system, "addon", optional="true").text = addon
    xml(manifest, system)
    repo_dir = root / "addons" / REPO
    repo_dir.mkdir()
    repo = ET.Element("addon", id=REPO, version="1.0.0", name="RAR Turbo CI repository",
                      **{"provider-name": "RAR Turbo CI"})
    ext = ET.SubElement(repo, "extension", point="xbmc.addon.repository")
    directory = ET.SubElement(ext, "dir")
    ET.SubElement(directory, "info").text = endpoint + "/addons.xml"
    ET.SubElement(directory, "datadir").text = endpoint
    metadata = ET.SubElement(repo, "extension", point="xbmc.addon.metadata")
    ET.SubElement(metadata, "platform").text = "all"
    xml(repo_dir / "addon.xml", repo)

    controller = root / "addons" / CONTROL
    controller.mkdir()
    addon = ET.Element("addon", id=CONTROL, version="1.0.0", name="RAR Turbo CI controller",
                       **{"provider-name": "RAR Turbo CI"})
    ET.SubElement(ET.SubElement(addon, "requires"), "import", addon="xbmc.python", version="3.0.0")
    ET.SubElement(addon, "extension", point="xbmc.service", library="controller.py")
    metadata = ET.SubElement(addon, "extension", point="xbmc.addon.metadata")
    ET.SubElement(metadata, "platform").text = "all"
    xml(controller / "addon.xml", addon)
    shutil.copyfile(HERE / "controller.py", controller / "controller.py")
    profile = root / "portable_data/userdata"
    fixture = profile / "rarturbo-integration-probe"
    fixture.mkdir(parents=True)
    settings = ET.Element("settings", version="2")
    ET.SubElement(settings, "setting", id="addons.autoupdates").text = "2"
    xml(profile / "guisettings.xml", settings)
    (fixture / "movie.bin").write_bytes(random.Random(22).randbytes(180000))
    maker = HERE.parents[1] / "tests/make_legacy_fixture.py"
    subprocess.run([sys.executable, str(maker), str(fixture / "movie.bin"),
                    str(fixture / "fixture.rar")], check=True)
    return fixture, first_zip, second, second_zip, legacy, legacy_zip


def phase(root, fixture, name, report):
    result = fixture / "result.json"
    result.unlink(missing_ok=True)
    (fixture / "fixture.json").write_text(json.dumps(
        {"schema": "rarturbo-install-ci-v1", "phase": name, "versions": VERSIONS}), encoding="utf-8")
    proc = subprocess.Popen([str(root / "Kodi.exe"), "-p", "-debug"], cwd=root)
    try:
        deadline = time.monotonic() + 180
        while not result.exists() and proc.poll() is None and time.monotonic() < deadline:
            time.sleep(1)
        require(result.is_file(), f"no result: {name}; Kodi exit={proc.poll()}")
        data = json.loads(result.read_text(encoding="utf-8"))
        (report / (name + ".json")).write_text(json.dumps(data, indent=2), encoding="utf-8")
        print(json.dumps(data), flush=True)
        require(data.get("ok"), f"phase {name} failed: {data.get('error')}")
        proc.wait(timeout=45)
        require(proc.returncode == 0, f"Kodi exit {proc.returncode}")
        return data
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=10)
        log = root / "portable_data/kodi.log"
        if log.is_file():
            shutil.copyfile(log, report / (name + ".log"))


def run(root, installer, native_zip, preindex, report):
    require(not root.exists() and not report.exists(), "test paths must be fresh")
    report.mkdir(parents=True)
    web = root.parent / (root.name + "-repo")
    web.mkdir()
    requests = []

    class Handler(SimpleHTTPRequestHandler):
        def log_request(self, code="-", size="-"):
            requests.append((self.command, self.path, str(code)))
        def log_message(self, fmt, *args):
            pass

    # Loopback only. No firewall/LAN/remote service or user profile.
    with ThreadingHTTPServer(("127.0.0.1", 0), partial(Handler, directory=str(web))) as server:
        server_thread = threading.Thread(target=server.serve_forever, daemon=True)
        server_thread.start()
        try:
            fixture, first_zip, second, second_zip, legacy, legacy_zip = setup_fixture(
                root, installer, native_zip, preindex, web,
                f"http://127.0.0.1:{server.server_port}")
            installed = phase(root, fixture, "install", report)
            first_files = verify_install(root, first_zip)
            before = phase(root, fixture, "restart", report)
            publish(web, [second, legacy])
            after = phase(root, fixture, "upgrade", report)
            second_files = verify_install(root, second_zip)
            legacy_files = verify_install(root, legacy_zip)
            require(before["rti_sha256"] == after["rti_sha256"], "unchanged RTI differs after upgrade")
            phase(root, fixture, "legacy", report)
            if installed["stock_available"]:
                phase(root, fixture, "stock-conflict", report)
                stock = phase(root, fixture, "stock-only", report)
                require(stock["rti_sha256"] == after["rti_sha256"], "stock rollback modified Turbo cache")
            for package_path in (first_zip, second_zip, legacy_zip):
                url = "/" + package_path.relative_to(web).as_posix()
                require(any(method == "GET" and path == url and code == "200"
                            for method, path, code in requests), "no real repo ZIP transfer: " + url)
            summary = {"repo_zip_installs_verified": True, "update_verified": True,
                       "installed_files": [first_files, second_files, legacy_files],
                       "stock_conflict_verified": installed["stock_available"],
                       "stock_rollback_verified": installed["stock_available"]}
            (report / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
            print(json.dumps(summary), flush=True)
            require(installed["stock_available"], "Stock RAR was absent; stock conflict matrix remains open")
        finally:
            server.shutdown()
            server_thread.join()
            (report / "http-requests.json").write_text(json.dumps(requests, indent=2), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "installer", "addon", "preindex-source", "report"):
        parser.add_argument("--" + name, type=Path, required=True)
    a = parser.parse_args()
    run(*(p.resolve() for p in (a.root, a.installer, a.addon, a.preindex_source, a.report)))
