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
from urllib.request import urlopen
from urllib.error import URLError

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
    digest_path = web / "addons.xml.sha256"
    digest_tmp = digest_path.with_suffix(".tmp")
    digest_tmp.write_text(hashlib.sha256(path.read_bytes()).hexdigest(), encoding="ascii")
    os.replace(digest_tmp, digest_path)


def verify_install(root, package_path):
    with zipfile.ZipFile(package_path) as archive:
        files = [info for info in archive.infolist() if not info.is_dir()]
        for info in files:
            actual = root / "portable_data/addons" / info.filename
            require(actual.is_file() and actual.read_bytes() == archive.read(info),
                    "installed package differs: " + info.filename)
    return len(files)


def official_stock(web):
    """Fetch exact official stock package verified in run 50605824438."""
    url = "https://mirrors.kodi.tv/addons/piers/vfs.rar+windows-x86_64/vfs.rar-22.0.5.zip"
    pinned = "0f8931674a13307de9fc282132b05ade07157434f64bd8ca074c6d5deac0a4a9"
    for attempt in range(3):
        try:
            with urlopen(url, timeout=25) as response:
                data = response.read(20 * 1024**2 + 1)
            break
        except (OSError, URLError) as exc:
            if attempt == 2:
                raise RuntimeError("pinned official stock unavailable") from exc
            time.sleep(2)
    require(len(data) <= 20 * 1024**2 and hashlib.sha256(data).hexdigest() == pinned,
            "official stock ZIP digest mismatch")
    target = web / "vfs.rar/vfs.rar-22.0.5.zip"
    target.parent.mkdir()
    target.write_bytes(data)
    with zipfile.ZipFile(target) as z:
        require(z.testzip() is None, "corrupt stock ZIP")
        manifest = ET.fromstring(z.read("vfs.rar/addon.xml"))
        require(manifest.get("id") == "vfs.rar" and manifest.get("version") == "22.0.5",
                "unexpected stock manifest")
        ext = manifest.find("extension[@point='kodi.vfs']")
        require(ext is not None and ext.get("library_windows") and
                "vfs.rar/" + ext.get("library_windows") in z.namelist(), "stock Windows binary missing")
    metadata = manifest.find("extension[@point='xbmc.addon.metadata']")
    if metadata is not None:
        for path in metadata.findall("path"):
            metadata.remove(path)
    print("Official stock ZIP SHA256=" + pinned, flush=True)
    return manifest, target


def compare_stock(clean, rollback):
    """Match correct data strictly; expose pre-existing, nonrepeatable wrong data.

    Never treat a bad seek as an exact read. Relax digest equality only if two
    independent stock-only boots already demonstrate differing wrong payloads
    with the same stable failure shape. All correct reads remain strict.
    """
    require(len(clean) >= 2, "need independent clean stock boots")
    require(all(x["read_bytes"] == rollback["read_bytes"] == 180000 for x in clean),
            "stock sequential read differs")
    outcomes = {}
    for key in ("seek_after_eof", "seek_fresh"):
        original = [x[key] for x in clean]
        restored = rollback[key]
        fields = ("position", "read_bytes", "exact")
        require(all(all(x[f] == restored[f] for f in fields) for x in original),
                "stock rollback differs from clean seek outcome: " + key)
        hashes = {x["sha256"] for x in original}
        variable_wrong = not restored["exact"] and len(hashes) > 1
        if not variable_wrong:
            require(len(hashes) == 1 and restored["sha256"] in hashes,
                    "stock seek payload changed from repeatable clean baseline: " + key)
        outcomes[key] = {"exact": restored["exact"], "read_bytes": restored["read_bytes"],
                         "nonrepeatable_wrong_payload_in_clean_stock": variable_wrong}
    return outcomes


def setup_fixture(root, installer, native_zip, preindex, web, endpoint, with_stock):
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
    stock, stock_zip = (None, None)
    if with_stock and not (root / "addons/vfs.rar/addon.xml").is_file():
        stock, stock_zip = official_stock(web)
        require(stock is not None, "pinned stock fixture unavailable; no stock runtime result")
    publish(web, [first, legacy] + ([stock] if stock is not None else []))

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
    ET.SubElement(directory, "checksum", verify="sha256").text = endpoint + "/addons.xml.sha256"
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
    ET.SubElement(settings, "setting", id="general.addonupdates").text = "2"
    ET.SubElement(settings, "setting", id="debug.showloginfo").text = "true"
    xml(profile / "guisettings.xml", settings)
    (fixture / "movie.bin").write_bytes(random.Random(22).randbytes(180000))
    maker = HERE.parents[1] / "tests/make_legacy_fixture.py"
    subprocess.run([sys.executable, str(maker), str(fixture / "movie.bin"),
                    str(fixture / "fixture.rar")], check=True)
    return fixture, first_zip, second, second_zip, legacy, legacy_zip, stock, stock_zip


def phase(root, fixture, name, report, stock_version=None):
    result = fixture / "result.json"
    result.unlink(missing_ok=True)
    (fixture / "fixture.json").write_text(json.dumps(
        {"schema": "rarturbo-install-ci-v1", "phase": name, "versions": VERSIONS, "stock_version": stock_version}), encoding="utf-8")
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


def run(root, installer, native_zip, preindex, report, gate):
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
            fixture, first_zip, second, second_zip, legacy, legacy_zip, stock_manifest, stock_zip = setup_fixture(
                root, installer, native_zip, preindex, web,
                f"http://127.0.0.1:{server.server_port}", gate == "stock")
            stock_version = stock_manifest.get("version") if stock_manifest is not None else None
            if gate == "stock":
                phase(root, fixture, "stock-install", report, stock_version)
                baseline = [phase(root, fixture, name, report)
                            for name in ("stock-baseline-a", "stock-baseline-b")]
            phase(root, fixture, "install", report, stock_version)
            first_files = verify_install(root, first_zip)
            if gate == "core":
                before = phase(root, fixture, "restart", report)
                publish(web, [second, legacy])
                after = phase(root, fixture, "upgrade", report)
                second_files = verify_install(root, second_zip)
                legacy_files = verify_install(root, legacy_zip)
                require(before["rti_sha256"] == after["rti_sha256"], "unchanged RTI differs after upgrade")
                conflict = phase(root, fixture, "legacy", report)
                require(conflict["rti_sha256"] == after["rti_sha256"], "RTI changed after legacy recovery")
                packages = (first_zip, second_zip, legacy_zip)
                summary = {"repo_zip_installs_verified": True, "update_verified": True,
                           "legacy_conflict_verified": True,
                           "installed_files": [first_files, second_files, legacy_files]}
            else:
                before = phase(root, fixture, "stock-stage", report, stock_version)
                require(before.get("stock_conflict_staged"), "stock not enabled for conflict test")
                phase(root, fixture, "stock-conflict", report)
                stock = phase(root, fixture, "stock-only", report)
                require(stock["rti_sha256"] == before["rti_sha256"], "stock rollback modified Turbo cache")
                if stock_zip is not None:
                    verify_install(root, stock_zip)
                seek_outcomes = compare_stock(baseline, stock)
                packages = (first_zip,) + ((stock_zip,) if stock_zip else ())
                summary = {"stock_conflict_verified": True, "stock_rollback_matches_clean_baseline": True,
                           "stock_sequential_bytes": stock["read_bytes"],
                           "stock_seek_after_eof_exact": stock["seek_after_eof"]["exact"],
                           "stock_seek_fresh_exact": stock["seek_fresh"]["exact"],
                           "stock_seek_outcomes": seek_outcomes}
            for package_path in packages:
                url = "/" + package_path.relative_to(web).as_posix()
                require(any(method == "GET" and path == url and code == "200"
                            for method, path, code in requests), "no real repo ZIP transfer: " + url)
            (report / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
            print(json.dumps(summary), flush=True)
        finally:
            server.shutdown()
            server_thread.join()
            (report / "http-requests.json").write_text(json.dumps(requests, indent=2), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "installer", "addon", "preindex-source", "report"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--gate", choices=("core", "stock"), required=True)
    a = parser.parse_args()
    run(*(p.resolve() for p in (a.root, a.installer, a.addon, a.preindex_source, a.report)), a.gate)
