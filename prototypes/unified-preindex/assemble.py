# SPDX-License-Identifier: GPL-2.0-or-later
"""Build a NEW experimental addon directory from pinned native and Preindex inputs."""
import argparse
import copy
from pathlib import Path
import re
import shutil
import tempfile
import xml.etree.ElementTree as ET

from rarturbo_preindex_entry import PREFIX, PROVIDERS

MODULES = ("service.py", "indexer.py", "cacheprobe.py", "retry.py", "incremental.py", "publisher.py")
ENTRY = "rarturbo_preindex_entry.py"
LANG = "resources/language"
EN = "resource.language.en_gb/strings.po"
ID_OFFSET = 1000


def require(value, message):
    if not value:
        raise ValueError(message)


def merge_manifest(native, preindex):
    root, worker = ET.fromstring(native), ET.fromstring(preindex)
    require(root.tag == "addon" and root.get("id") in PROVIDERS, "Wrong native provider")
    require(worker.get("id") == "service.rarturbo.preindex" and worker.get("version") == "0.2.3",
            "Wrong Preindex source version (expected 0.2.3)")
    ext = root.findall("extension")
    require(ext and ext[0].get("point") == "kodi.vfs" and
            sum(x.get("point") == "kodi.vfs" for x in ext) == 1, "Expected native VFS primary extension")
    require(not any(x.get("point") == "xbmc.service" for x in ext), "Existing service extension")
    req = root.find("requires")
    require(req is not None, "Missing ABI requires")
    py = worker.find("requires")
    imports = list(py) if py is not None else []
    require(len(imports) == 1 and imports[0].attrib == {"addon": "xbmc.python", "version": "3.0.0"},
            "Unexpected worker API requirements")
    require(not any(x.get("addon") == "xbmc.python" for x in req), "Duplicate Python requirement")
    req.append(copy.deepcopy(imports[0]))
    root.insert(list(root).index(ext[0]) + 1, ET.Element("extension", point="xbmc.service", library=ENTRY))
    return root


def merge_settings(native, preindex, provider):
    root, worker = ET.fromstring(native), ET.fromstring(preindex)
    sections = root.findall("section")
    require(len(sections) == 1 and sections[0].get("id") == provider, "Wrong native settings section")
    sources = worker.findall("section")
    require(len(sources) == 1 and sources[0].get("id") == "service.rarturbo.preindex", "Wrong Preindex settings")
    existing = {e.get("id") for e in root.iter("setting")}
    require("rarturbo_enabled" in existing, "Expected Turbo setting")
    categories = {e.get("id") for e in sections[0].findall("category")}
    for category in sources[0].findall("category"):
        item = copy.deepcopy(category)
        item.set("id", PREFIX + item.get("id"))
        require(item.get("id") not in categories, "Category collision")
        categories.add(item.get("id"))
        for e in item.iter():
            if e.tag == "setting":
                key = PREFIX + e.get("id")
                require(key not in existing, "Setting collision")
                existing.add(key)
                e.set("id", key)
            for attr in ("label", "help"):
                if attr in e.attrib:
                    e.set(attr, str(int(e.get(attr)) + ID_OFFSET))
            if e.tag == "heading" and e.text:
                e.text = str(int(e.text) + ID_OFFSET)
        sections[0].append(item)
    return root


def translated_strings(text):
    # The input is the reviewed 0.2.3 English catalog. Preserve msgid/msgstr,
    # remove its file header, and allocate a disjoint label ID range.
    start = text.index('msgctxt "#')
    body = text[start:]
    body = re.sub(r'msgctxt "#(\d+)"', lambda m: f'msgctxt "#{int(m.group(1)) + ID_OFFSET}"', body)
    body = body.replace('msgid "General"', 'msgid "Preindex"').replace(
        'msgid "Shared index"', 'msgid "Preindex publishing"')
    return body


def assemble(native, preindex, output):
    native, preindex, output = (Path(p).resolve() for p in (native, preindex, output))
    require(native.is_dir() and preindex.is_dir(), "Missing input directory")
    require(not output.exists() and not output.is_relative_to(native) and not output.is_relative_to(preindex),
            "Output must be new and outside source directories")
    manifest = merge_manifest((native / "addon.xml").read_bytes(), (preindex / "addon.xml").read_bytes())
    settings = merge_settings((native / "resources/settings.xml").read_bytes(),
                              (preindex / "resources/settings.xml").read_bytes(), manifest.get("id"))
    require(not (native / ENTRY).exists() and not (native / "rarturbo_preindex").exists(), "Already assembled")
    body = translated_strings((preindex / LANG / EN).read_text(encoding="utf-8-sig"))
    ids = set(re.findall(r'msgctxt "#(\d+)"', body))
    for catalog in (native / LANG).glob("*/strings.po"):
        old = catalog.read_text(encoding="utf-8-sig")
        require(not ids.intersection(re.findall(r'msgctxt "#(\d+)"', old)), "Localization collision")
    # Validate that all newly assigned labels have a fallback English string.
    for e in settings.iter():
        if e.tag == "category" and (e.get("id") or "").startswith(PREFIX):
            for child in e.iter():
                for label in (child.get("label"), child.get("help"), child.text if child.tag == "heading" else None):
                    if label:
                        require(label in ids, "Missing worker label")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        staging = Path(temp) / "addon"
        shutil.copytree(native, staging)
        ET.ElementTree(manifest).write(staging / "addon.xml", encoding="utf-8", xml_declaration=True)
        ET.ElementTree(settings).write(staging / "resources/settings.xml", encoding="utf-8", xml_declaration=True)
        catalog = staging / LANG / EN
        catalog.write_text(catalog.read_text(encoding="utf-8-sig") + "\n" + body, encoding="utf-8")
        shutil.copyfile(Path(__file__).with_name(ENTRY), staging / ENTRY)
        modules = staging / "rarturbo_preindex"
        modules.mkdir()
        for name in MODULES:
            shutil.copyfile(preindex / name, modules / name)
        require(not output.exists(), "Output appeared during assembly")
        staging.rename(output)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("native", type=Path)
    p.add_argument("preindex", type=Path)
    p.add_argument("output", type=Path)
    a = p.parse_args()
    assemble(a.native, a.preindex, a.output)
