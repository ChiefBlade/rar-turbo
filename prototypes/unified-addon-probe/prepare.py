# SPDX-License-Identifier: GPL-2.0-or-later
"""Prepare a manifest-only experiment. Never run against a real Kodi installation."""
from pathlib import Path
import argparse
import xml.etree.ElementTree as ET

PROBE_SCRIPT = "rarturbo_integration_probe.py"
FLAG = "rarturbo_probe_flag"
CONTROL_ID = "service.rarturbo.integrationprobe"
IDS = {"vfs.rar", "vfs.rar.turbo"}
PYTHON_VERSION = "3.0.0"

def require(condition, message):
    if not condition:
        raise ValueError(message)

def manifest(source):
    root = ET.fromstring(source)
    require(root.tag == "addon" and root.get("id") in IDS, "Unexpected RAR provider")
    extensions = root.findall("extension")
    require(extensions and extensions[0].get("point") == "kodi.vfs", "VFS must remain the main type")
    require(sum(e.get("point") == "kodi.vfs" for e in extensions) == 1, "Expected exactly one VFS")
    require(not any(e.get("point") == "xbmc.service" for e in extensions), "Service already present")
    requires = root.find("requires")
    require(requires is not None, "Missing existing binary API dependencies")
    require(not any(e.get("addon") == "xbmc.python" for e in requires), "Existing Python dependency needs review")
    ET.SubElement(requires, "import", addon="xbmc.python", version=PYTHON_VERSION)
    # Keep every original VFS attribute, metadata element, ID, version,
    # ABI dependency and platform library reference unchanged.
    pos = list(root).index(extensions[0]) + 1
    root.insert(pos, ET.Element("extension", point="xbmc.service", library=PROBE_SCRIPT))
    return root

def settings(source, provider):
    root = ET.fromstring(source)
    require(root.tag == "settings", "Unknown settings format")
    sections = root.findall("section")
    require(len(sections) == 1 and sections[0].get("id") == provider, "Unexpected settings section")
    require(not any(s.get("id") == FLAG for s in root.iter("setting")), "Probe setting collision")
    require(not any(c.get("id") == "rarturbo_probe" for c in root.iter("category")), "Probe category collision")
    category = ET.SubElement(sections[0], "category", id="rarturbo_probe", label="30990")
    group = ET.SubElement(category, "group", id="1")
    setting = ET.SubElement(group, "setting", id=FLAG, type="boolean", label="30991")
    ET.SubElement(setting, "default").text = "false"
    ET.SubElement(setting, "control", type="toggle")
    return root

def write_xml(path, root):
    ET.ElementTree(root).write(path, encoding="utf-8", xml_declaration=True)

def enable_test_addons(kodi_root, addon_ids):
    path = kodi_root / "system" / "addon-manifest.xml"
    root = ET.parse(path).getroot()
    require(root.tag == "addons", "Unrecognized Kodi system manifest")
    # Only in the disposable test extraction. New addons are otherwise
    # discovered disabled on a fresh profile (AddonDatabase::SyncInstalled).
    for entry in list(root):
        if entry.tag == "addon" and entry.text == "vfs.rar" and "vfs.rar" not in addon_ids:
            root.remove(entry)
    for addon_id in addon_ids:
        require(not any(e.text == addon_id for e in root.findall("addon")), "Already registered in test manifest")
        ET.SubElement(root, "addon", optional="true").text = addon_id
    write_xml(path, root)

def prepare(kodi_root, mode):
    # This gate protects ordinary installations, including portable Kodi.
    require((kodi_root / ".rarturbo-disposable-ci").is_file(), "Not a designated disposable test extraction")
    require((kodi_root / "Kodi.exe").is_file(), "Missing Windows Kodi executable")
    provider = "vfs.rar.turbo"
    addon = kodi_root / "addons" / provider
    original = ET.parse(addon / "addon.xml").getroot()
    require(original.get("id") == provider, "Wrong native addon")
    require(not (kodi_root / "portable_data").exists(), "Test profile must be new")
    settings_path = addon / "resources" / "settings.xml"
    merged_settings = settings(settings_path.read_bytes(), provider)
    original_strings = addon / "resources/language/resource.language.en_gb/strings.po"
    strings = original_strings.read_text(encoding="utf-8-sig")
    require('#30990' not in strings and '#30991' not in strings, "Language ID collision")
    original_strings.write_text(strings + '\nmsgctxt "#30990"\nmsgid "Integration probe"\nmsgstr ""\n\nmsgctxt "#30991"\nmsgid "Probe persistence"\nmsgstr ""\n', encoding="utf-8")
    write_xml(settings_path, merged_settings)
    if mode == "hybrid":
        write_xml(addon / "addon.xml", manifest((addon / "addon.xml").read_bytes()))
        script_dir, addon_ids = addon, [provider]
    elif mode == "control":
        script_dir = kodi_root / "addons" / CONTROL_ID
        script_dir.mkdir()
        control = ET.Element("addon", id=CONTROL_ID, version="1.0.0", name="RAR Turbo integration probe", **{"provider-name": "RAR Turbo"})
        req = ET.SubElement(control, "requires")
        ET.SubElement(req, "import", addon="xbmc.python", version=PYTHON_VERSION)
        ET.SubElement(control, "extension", point="xbmc.service", library=PROBE_SCRIPT)
        metadata = ET.SubElement(control, "extension", point="xbmc.addon.metadata")
        ET.SubElement(metadata, "platform").text = "all"
        ET.SubElement(metadata, "summary", lang="en_GB").text = "Disposable test only"
        ET.SubElement(metadata, "description", lang="en_GB").text = "Tests native RAR and Python settings."
        write_xml(script_dir / "addon.xml", control)
        addon_ids = [provider, CONTROL_ID]
    else:
        raise ValueError("Unknown mode")
    require(not (script_dir / PROBE_SCRIPT).exists(), "Refusing to overwrite an existing script")
    (script_dir / PROBE_SCRIPT).write_bytes(Path(__file__).with_name(PROBE_SCRIPT).read_bytes())
    # Do not touch the packaged test's original binary. Stock RAR is removed
    # only from CI's disposable copy to avoid two handlers for rar://.
    stock = kodi_root / "addons" / "vfs.rar"
    if stock.exists():
        import shutil
        shutil.rmtree(stock)
    enable_test_addons(kodi_root, addon_ids)

if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("kodi_root", type=Path)
    p.add_argument("mode", choices=("hybrid", "control"))
    a = p.parse_args()
    prepare(a.kodi_root.resolve(), a.mode)
