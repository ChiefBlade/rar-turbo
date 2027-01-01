# SPDX-License-Identifier: GPL-2.0-or-later
"""Reproduce .20 using the already verified .18 Windows x64 artifact, no native rebuild."""
import hashlib
from pathlib import Path
import runpy
import sys
import tempfile
import zipfile

src,out=map(Path,sys.argv[1:])
SHA18="6c8772661ad55e11a4f2c9c92973796ca76221b2411d24a5b5c47dca4dad279d"
assert hashlib.sha256(src.read_bytes()).hexdigest()==SHA18
mod=runpy.run_path(str(Path(__file__).with_name("scheduler-overlay.py")))
assert mod["VERSION"]=="22.0.5.20"
prefix="vfs.rar.turbo/"
with tempfile.TemporaryDirectory() as d:
    p=Path(d)
    with zipfile.ZipFile(src) as z:
        names=z.namelist()
        assert z.testzip() is None and len(names)==len(set(names))
        assert all(n.startswith(prefix) and ".." not in Path(n).parts and "\\" not in n for n in names)
        z.extractall(p)
        original={n:hashlib.sha256(z.read(n)).hexdigest() for n in names if not n.endswith("/")}
    mod["overlay"](p/prefix)
    with zipfile.ZipFile(out,"x",zipfile.ZIP_DEFLATED) as z:
        for f in sorted(p.rglob("*")):
            if f.is_file(): z.write(f,f.relative_to(p).as_posix())
    with zipfile.ZipFile(out) as z:
        assert z.testzip() is None
        for n,h in original.items():
            if n==prefix+"addon.xml" or n==prefix+"resources/settings.xml" or n.startswith(prefix+"resources/language/") or n.startswith(prefix+"rarturbo_preindex"):
                continue
            assert hashlib.sha256(z.read(n)).hexdigest()==h,n
        dlls=[n for n in original if n.endswith(".dll")]
        assert len(dlls)==1
        print("Native DLL byte-identical:",original[dlls[0]])
print(out.name,hashlib.sha256(out.read_bytes()).hexdigest())
