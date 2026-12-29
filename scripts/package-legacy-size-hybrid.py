# SPDX-License-Identifier: GPL-2.0-or-later
"""Assemble the Windows test hybrid with the exact previous worker inputs."""
import sys
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
import hashlib

native_zip, assembly, preindex, output = (Path(p).resolve() for p in sys.argv[1:])
sys.path.insert(0, str(assembly))
from assemble import assemble
from package_test import check_zip, verify_source, verify_merged, treezip

verify_source(preindex)
with tempfile.TemporaryDirectory() as temp:
    root = Path(temp)
    with zipfile.ZipFile(native_zip) as z:
        check_zip(z)
        assert all(n.startswith("vfs.rar.turbo/") for n in z.namelist())
        z.extractall(root)
    native = root / "vfs.rar.turbo"
    manifest = ET.parse(native / "addon.xml").getroot()
    assert manifest.get("id") == "vfs.rar.turbo" and manifest.get("version") == "22.0.5.13"
    hybrid = root / "hybrid"
    assemble(native, preindex, hybrid)
    mp = hybrid / "addon.xml"
    tree = ET.parse(mp)
    tree.getroot().set("version", "22.0.5.14")
    tree.write(mp, encoding="utf-8", xml_declaration=True)
    verify_merged(native, hybrid, preindex, "22.0.5.14")
    treezip(hybrid, output, "vfs.rar.turbo/")
print("Windows hybrid:", output.name, hashlib.sha256(output.read_bytes()).hexdigest())
