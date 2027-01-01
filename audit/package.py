# SPDX-License-Identifier: GPL-2.0-or-later
"""Build a deterministic Kodi install ZIP containing only executable sources."""
from pathlib import Path
import sys
import zipfile
import xml.etree.ElementTree as ET

base=Path(__file__).parent/"script.rarturbo.audit"
addon=ET.parse(base/"addon.xml").getroot()
assert addon.attrib["id"]==base.name and addon.attrib["version"]=="0.5.2"
out=Path(sys.argv[1])
files=("addon.xml","cacheprobe.py","control.py","default.py","exclusions.py","headers.py","incremental.py","indexer.py","publisher.py","record2.py")
with zipfile.ZipFile(out,"x") as z:
    for name in files:
        p=base/name
        if p.suffix==".py":
            compile(p.read_bytes(),str(p),"exec")
        zi=zipfile.ZipInfo(base.name+"/"+name,date_time=(2026,1,1,0,0,0))
        zi.compress_type=zipfile.ZIP_DEFLATED
        z.writestr(zi,p.read_bytes())
with zipfile.ZipFile(out) as z:
    assert z.testzip() is None
print(out, out.stat().st_size)
