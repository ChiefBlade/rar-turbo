# SPDX-License-Identifier: GPL-2.0-or-later
"""Package a staged, patched Kodi 22 VFS without modifying its upstream installation."""
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

ID = "vfs.rar.turbo"


def package(root, target, platform):
    if platform not in ("windows", "android"):
        raise ValueError("Unsupported target")
    xml = root / "addon.xml"
    settings = root / "resources/settings.xml"
    manifest = ET.parse(xml).getroot()
    config = ET.parse(settings).getroot()
    vfs = manifest.find("extension[@point='kodi.vfs']")
    if manifest.get("id") != "vfs.rar" or vfs is None or vfs.get("protocols") != "rar":
        raise ValueError("Unexpected provider")
    lib = vfs.get("library_" + platform, "")
    if not lib or Path(lib).name != lib or not (root / lib).is_file():
        raise ValueError("Missing target library")
    section = config.find("section[@id='vfs.rar']")
    if section is None or section.find(".//setting[@id='rarturbo_enabled']") is None:
        raise ValueError("Missing Turbo settings")
    section.set("id", ID)
    manifest.set("id", ID)
    manifest.set("name", "RAR archive support (Turbo)")
    # Independent package revision. Keep binary API dependencies unchanged.
    manifest.set("version", "22.0.5.15")
    overrides = {xml: manifest, settings: config}
    with ZipFile(target, "x", ZIP_DEFLATED) as out:
        for path in sorted(root.rglob("*")):
            if not path.is_file():
                continue
            name = ID + "/" + path.relative_to(root).as_posix()
            if path in overrides:
                out.writestr(name, ET.tostring(overrides[path], encoding="utf-8", xml_declaration=True))
            else:
                out.write(path, name)
    with ZipFile(target) as check:
        if check.testzip() or ET.fromstring(check.read(ID + "/addon.xml")).get("id") != ID:
            raise ValueError("Invalid ZIP")


if __name__ == "__main__":
    package(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3])
