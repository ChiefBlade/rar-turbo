# SPDX-License-Identifier: GPL-2.0-or-later
"""Assemble private hybrid test packages from the pinned native artifacts."""
import argparse
import hashlib
import io
import json
from pathlib import Path
import plistlib
import shutil
import struct
import tempfile
import xml.etree.ElementTree as ET
import zipfile

from assemble import assemble, MODULES, ENTRY, LANG, EN

VERSION = "22.0.5.7"
IOS_LABEL = "22.0.5.8-hybrid1"
NATIVE = {
    "windows-x64": "ca362688d2eaf203344747920efee81c1c91148e3caa301d5fa989b23e2ae948",
    "android-arm64": "ce551fbb8e340b0473803fc4549d345352cd9cfc9bbb3b913b48e521f191eed8",
    "android-arm32": "a4a8f9742ebc383f69870fdf8157f2cb180f1656bb36e90e7bfc5ba2aa4ae161",
}
IOS_HASH = "9df4ee0c1683bd2794a0c397a38dc9da1a33ca835cdad8ad6676e2ad4261c46f"
PREINDEX = {
    "addon.xml": "9aaa3e3f70cee08dc7c712b14255a9fd946929e5",
    "resources/settings.xml": "1df3c234fd8c8c80f4099e361fad97c0cb8daab4",
    LANG + "/" + EN: "00cbe970acf9126b3fb0ea3bd407fa56a7568940",
    "service.py": "389903c2366f017d4d9192f00c57d14e2708a0c9",
    "indexer.py": "ec43c1b1bb1ba386557cf0b70c4cd8c7456ae472",
    "cacheprobe.py": "63929fb95b9577cc47d6ced0ad44219373d3b830",
    "retry.py": "d8f4dc267a665ce728998ade22de85c406a14a97",
    "incremental.py": "627fb5920712bb12418566072752d34a2f569300",
    "publisher.py": "2105feda111b72fcffa99a0e8c7808398802434e",
}
OVERLAY = ["addon.xml", "resources/settings.xml", LANG + "/" + EN, ENTRY] + ["rarturbo_preindex/" + p for p in MODULES]


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def verify_source(preindex):
    for rel, expected in PREINDEX.items():
        data = (preindex / rel).read_bytes()
        require(hashlib.sha1(f"blob {len(data)}\0".encode() + data).hexdigest() == expected, "Wrong pinned source: " + rel)


def check_zip(z):
    names = z.namelist()
    require(len(names) == len(set(names)) and z.testzip() is None, "Bad or duplicate ZIP entries")
    for n in names:
        require(not n.startswith(("/", "\\")) and "\\" not in n and ".." not in n.split("/") and ":" not in n, "Unsafe ZIP entry")


def treezip(folder, target, prefix=""):
    with zipfile.ZipFile(target, "x", zipfile.ZIP_DEFLATED) as z:
        for p in sorted(folder.rglob("*")):
            if p.is_file():
                z.write(p, prefix + p.relative_to(folder).as_posix())
    with zipfile.ZipFile(target) as z:
        check_zip(z)
        for p in folder.rglob("*"):
            if p.is_file():
                require(z.read(prefix + p.relative_to(folder).as_posix()) == p.read_bytes(), "ZIP payload differs")


def verify_merged(native, hybrid, preindex, version):
    old = ET.parse(native / "addon.xml").getroot()
    new = ET.parse(hybrid / "addon.xml").getroot()
    require(new.get("id") == old.get("id") and new.get("version") == version, "Wrong addon identity/version")
    require(new.findall("extension")[0].attrib == old.findall("extension")[0].attrib, "VFS extension changed")
    require([e.attrib for e in new.findall("requires/import") if e.get("addon") != "xbmc.python"] == [e.attrib for e in old.findall("requires/import")], "Native ABI requirements changed")
    require(len(new.findall("extension[@point='xbmc.service']")) == 1, "Worker extension missing")
    manifest = ET.parse(hybrid / "resources/settings.xml").getroot()
    for key in ("enabled", "full_library", "publish_shared"):
        require(manifest.find(f".//setting[@id='rarturbo_preindex_{key}']/default").text == "false", "Unsafe worker default")
    for p in native.rglob("*"):
        if p.is_file() and p.relative_to(native).as_posix() not in OVERLAY:
            require(p.read_bytes() == (hybrid / p.relative_to(native)).read_bytes(), "Native payload changed: " + p.name)
    for module in MODULES:
        require((hybrid / "rarturbo_preindex" / module).read_bytes() == (preindex / module).read_bytes(), "Worker source changed")


def replace_once(text, old, new):
    require(text.count(old) == 1, "Pinned iOS packer structure changed")
    return text.replace(old, new)


def ios_package(inputs, preindex, work, dest):
    outer = inputs / "RAR-Turbo-22.0.5.8-testpaket.zip"
    require(sha(outer.read_bytes()) == IOS_HASH, "Wrong iOS .8 package")
    prefix = "RAR-Turbo-22.0.5.8/"
    native = work / "ios-native"
    native.mkdir()
    dest.mkdir()
    with zipfile.ZipFile(outer) as z:
        check_zip(z)
        original_xml = z.read(prefix + "addon.xml")
        artifact = z.read(prefix + "ios-22.0.5.8.zip")
        packer = z.read(prefix + "Skapa-Turbo-22.0.5.8.py").decode("utf-8-sig")
        cmd = z.read(prefix + "Skapa-Turbo-22.0.5.8.cmd").decode("utf-8-sig")
    (native / "addon.xml").write_bytes(original_xml)
    (dest / "addon.xml").write_bytes(original_xml)
    (dest / "ios-22.0.5.8.zip").write_bytes(artifact)
    with zipfile.ZipFile(io.BytesIO(artifact)) as z:
        check_zip(z)
        for n in z.namelist():
            if n.startswith("resources/") and not n.endswith("/"):
                z.extract(n, native)
        binary = z.read("vfs.rar.22.0.5.dylib")
        require(struct.unpack_from('<II', binary) == (0xfeedfacf, 0x100000c), "Wrong iOS Mach-O/architecture")
    hybrid = work / "ios-hybrid"
    assemble(native, preindex, hybrid)
    verify_merged(native, hybrid, preindex, "22.0.5")
    overlay = dest / "hybrid-overlay.zip"
    with zipfile.ZipFile(overlay, "x", zipfile.ZIP_DEFLATED) as z:
        for n in OVERLAY:
            z.write(hybrid / n, n)
    expected = {n: sha((hybrid / n).read_bytes()) for n in OVERLAY}
    packer = replace_once(packer, "VERSION = '22.0.5.8'", f"VERSION = '{IOS_LABEL}'")
    # Reuse the original .8 baseline/ABI/Mach-O checks without changing the binary.
    packer = replace_once(packer, "    patched=patch_id(b)", '''    # Overlay only the reviewed hybrid manifest, settings, catalog and worker files.
    expected_overlay = ''' + repr(expected) + '''
    with zipfile.ZipFile(folder/'hybrid-overlay.zip') as overlay:
        check(overlay.testzip() is None and len(overlay.namelist()) == len(expected_overlay)
              and set(overlay.namelist()) == set(expected_overlay), 'Fel hybrid-overlay')
        for rel, expected in expected_overlay.items():
            data=overlay.read(rel)
            check(hashlib.sha256(data).hexdigest() == expected, 'Fel hybrid-resurs: '+rel)
            changes[XML.rsplit('/',1)[0]+'/'+rel]=data
    patched=patch_id(b)''')
    packer = replace_once(packer, "            check(z.read(XML)==xml,'Fel addon.xml i IPA')", "            check(z.read(XML)==changes[XML],'Fel hybrid addon.xml i IPA')")
    script = f"Skapa-Turbo-{IOS_LABEL}.py"
    (dest / script).write_text(packer, encoding="utf-8")
    (dest / f"Skapa-Turbo-{IOS_LABEL}.cmd").write_bytes(cmd.replace("Skapa-Turbo-22.0.5.8.py", script).encode("utf-8"))
    # Smoke-test only: fixture with pinned binary and account-independent metadata,
    # not a runnable Kodi IPA. Execute only the reviewed project packer.
    ns = {"__name__": "package_test"}
    exec(compile(packer, script, "exec"), ns)
    fixture = dest.parent / ns["BASELINE"]
    with zipfile.ZipFile(fixture, "x") as z:
        z.writestr(ns["ROOT"] + "Info.plist", plistlib.dumps({"CFBundleIdentifier": "org.xbmc.kodi-ios.rarturbotest", "NSBonjourServices": ["_smb._tcp"], "NSLocalNetworkUsageDescription": "fixture only"}))
        z.writestr(ns["XML"], original_xml)
        z.writestr(ns["FRAMEWORK"], ns["patch_id"](binary))
    try:
        result = ns["create"](dest)
        with zipfile.ZipFile(result) as z:
            require(z.read(ns["FRAMEWORK"]) == ns["patch_id"](binary), "iOS binary changed")
            require(z.read(ns["XML"]) == (hybrid / "addon.xml").read_bytes(), "iOS hybrid manifest differs")
            require(z.read(ns["XML"].rsplit('/',1)[0]+'/'+ENTRY) == (hybrid/ENTRY).read_bytes(), "Missing worker in IPA")
        result.unlink()
    finally:
        fixture.unlink()
    return {"base": ".8", "native_sha256": sha(binary), "simulated_ipa": "pass", "device_test": "pending"}


def run(inputs, output):
    preindex = inputs / "preindex"
    verify_source(preindex)
    output.mkdir()
    report = {}
    with tempfile.TemporaryDirectory() as td:
        work = Path(td)
        for platform, expected in NATIVE.items():
            source = inputs / f"vfs.rar.turbo-22.0.5.6-{platform}.zip"
            require(sha(source.read_bytes()) == expected, "Wrong native input: " + platform)
            temp = work / platform
            with zipfile.ZipFile(source) as z:
                check_zip(z)
                z.extractall(temp)
            native = temp / "vfs.rar.turbo"
            binary = (native / ("vfs.rar.dll" if platform.startswith("windows") else "libvfs.rar.so")).read_bytes()
            if platform == "windows-x64":
                pe = struct.unpack_from('<I', binary, 60)[0]
                require(binary[:2] == b'MZ' and binary[pe:pe+4] == b'PE\0\0' and struct.unpack_from('<H', binary, pe+4)[0] == 0x8664, "Wrong Windows ABI")
            else:
                require(binary[:4] == b'\x7fELF' and binary[5] == 1 and (binary[4], struct.unpack_from('<H', binary, 18)[0]) == ((2, 183) if platform.endswith("arm64") else (1, 40)), "Wrong Android ABI")
            hybrid = temp / "hybrid"
            assemble(native, preindex, hybrid)
            manifest = ET.parse(hybrid / "addon.xml")
            manifest.getroot().set("version", VERSION)
            manifest.write(hybrid / "addon.xml", encoding="utf-8", xml_declaration=True)
            verify_merged(native, hybrid, preindex, VERSION)
            target = output / f"vfs.rar.turbo-{VERSION}-hybrid-{platform}.zip"
            treezip(hybrid, target, "vfs.rar.turbo/")
            report[platform] = {"base": ".6", "manifest_version": VERSION, "native_sha256": sha(binary), "zip_sha256": sha(target.read_bytes()), "static_gate": "pass", "device_test": "pending"}
        report["ios-arm64"] = ios_package(inputs, preindex, work, output / f"RAR-Turbo-{IOS_LABEL}")
    (output / "PACKAGE-REPORT.json").write_text(json.dumps(report, indent=2) + "\n")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inputs", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(run(args.inputs, args.output), indent=2))
