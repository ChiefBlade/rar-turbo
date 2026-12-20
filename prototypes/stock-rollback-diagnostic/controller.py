# SPDX-License-Identifier: GPL-2.0-or-later
"""CI-only extension of the previously verified installation controller."""
import ctypes
from ctypes import wintypes
import hashlib
from pathlib import Path
import sys
import xml.etree.ElementTree as ET
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parent))
import base_controller as base

original_run = base.run


def module_status(provider):
    # Ask Windows about the exact installed DLL path, not just its basename.
    folder = base.BASE.parent.parent / "addons" / provider
    manifest = folder / "addon.xml"
    if not manifest.exists():
        return {"installed": False, "loaded": False}
    ext = ET.parse(manifest).getroot().find("extension[@point='kodi.vfs']")
    library = (folder / ext.attrib["library_windows"]).resolve()
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    get_handle = kernel.GetModuleHandleW
    get_handle.argtypes = [wintypes.LPCWSTR]
    get_handle.restype = wintypes.HMODULE
    get_path = kernel.GetModuleFileNameW
    get_path.argtypes = [wintypes.HMODULE, wintypes.LPWSTR, wintypes.DWORD]
    get_path.restype = wintypes.DWORD
    handle = get_handle(str(library))
    outcome = {"installed": True, "loaded": bool(handle),
               "dll": library.name,
               "sha256": hashlib.sha256(library.read_bytes()).hexdigest()}
    if handle:
        buf = ctypes.create_unicode_buffer(32768)
        base.require(get_path(handle, buf, len(buf)) != 0, "cannot inspect loaded DLL path")
        outcome["exact_path"] = Path(buf.value).resolve() == library
    return outcome


def observed_module(provider):
    try:
        return module_status(provider)
    except Exception as exc:
        return {"error": type(exc).__name__ + ": " + str(exc)}


def inspect_fresh():
    root = "rar://" + quote(str(base.BASE / "fixture.rar"), safe="") + "/"
    sources = {"movie.bin": (base.BASE / "movie.bin").read_bytes()}
    for path in sorted(base.BASE.glob("fixture.*")):
        if path.is_file() and path.suffix not in (".json", ".tmp"):
            sources[path.name] = path.read_bytes()
    checks = []
    modules = None
    for _ in range(3):
        handle = base.xbmcvfs.File(root + "movie.bin")
        try:
            position = handle.seek(100123, 0)
            data = bytes(handle.readBytes(1234)) if position == 100123 else b""
            if modules is None:
                # Inspect while the VFS file handle is still open.
                modules = {p: observed_module(p) for p in (base.STOCK, base.TURBO)}
            matches = {name: content.find(data) for name, content in sources.items()
                       if data and content.find(data) >= 0}
            checks.append({"position": position, "length": len(data),
                           "exact": data == sources["movie.bin"][100123:101357],
                           "sha256": hashlib.sha256(data).hexdigest(),
                           "source_offsets": matches})
        finally:
            handle.close()
    return modules, checks


def run(config, report):
    phase = config["phase"]
    if phase in ("stock-fresh-control", "stock-fresh-install"):
        original_run(dict(config, phase="stock-baseline-a" if phase == "stock-fresh-control" else "stock-install"), report)
    else:
        original_run(config, report)
    if phase in ("stock-baseline-a", "stock-only", "stock-fresh-control"):
        modules, checks = inspect_fresh()
        report.update({"modules": modules, "fresh_probes": checks})



base.run = run
if __name__ == "__main__":
    base.main()
