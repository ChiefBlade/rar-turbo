# SPDX-License-Identifier: GPL-2.0-or-later
"""Assemble the Windows test hybrid with the exact previous worker inputs."""
import sys
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
import hashlib
import shutil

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
    assert manifest.get("id") == "vfs.rar.turbo" and manifest.get("version") == "22.0.5.15"
    hybrid = root / "hybrid"
    assemble(native, preindex, hybrid)
    mp = hybrid / "addon.xml"
    tree = ET.parse(mp)
    tree.getroot().set("version", "22.0.5.18")
    tree.write(mp, encoding="utf-8", xml_declaration=True)
    verify_merged(native, hybrid, preindex, "22.0.5.18")
    # Start from the exact pinned worker, then apply only the RTI2-aware
    # readers. Publisher, retry scheduling and service entry stay unchanged.
    overlay=Path(__file__).resolve().parents[1]/"worker"
    for name in ("cacheprobe.py","incremental.py","record2.py"):
        src=overlay/name
        compile(src.read_bytes(),str(src),"exec")
        shutil.copyfile(src,hybrid/"rarturbo_preindex"/name)
    treezip(hybrid, output, "vfs.rar.turbo/")
    with zipfile.ZipFile(output) as z:
        assert z.testzip() is None
        for name in ("cacheprobe.py","incremental.py","record2.py"):
            assert z.read("vfs.rar.turbo/rarturbo_preindex/"+name)==(overlay/name).read_bytes()
print("Windows hybrid:", output.name, hashlib.sha256(output.read_bytes()).hexdigest())
