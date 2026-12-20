# SPDX-License-Identifier: GPL-2.0-or-later
"""Packaging checks independent of Kodi/Windows."""
import hashlib
from pathlib import Path
import tempfile
import unittest
import xml.etree.ElementTree as ET
import zipfile

from run import package, publish, verify_install, compare_stock, VERSIONS, TURBO


class PackageTests(unittest.TestCase):
    def test_versions_preserve_files_and_source(self):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            source = base / "source"
            source.mkdir()
            addon = source / "addon.xml"
            addon.write_text(f'<addon id="{TURBO}" version="22.0.5.6"><extension point="kodi.vfs" library_windows="test.dll"/><extension point="xbmc.service" library="entry.py"/></addon>')
            dll = source / "test.dll"
            dll.write_bytes(bytes(range(256)))
            (source / "entry.py").write_bytes(b"pass\n")
            web = base / "repo"
            for version in VERSIONS:
                manifest, archive = package(source, web, version)
                self.assertEqual(manifest.get("version"), version)
                with zipfile.ZipFile(archive) as z:
                    self.assertIsNone(z.testzip())
                    self.assertEqual(z.read(TURBO + "/test.dll"), dll.read_bytes())
                    self.assertEqual(z.read(TURBO + "/entry.py"), b"pass\n")
                    self.assertEqual(ET.fromstring(z.read(TURBO + "/addon.xml")).get("version"), version)
                    self.assertEqual(z.namelist()[0], TURBO + "/")
                    z.extractall(base / "portable_data/addons")
                self.assertEqual(verify_install(base, archive), 3)
                publish(web, [manifest])
                self.assertEqual(ET.parse(web / "addons.xml").getroot()[0].get("version"), version)
                self.assertEqual((web / "addons.xml.sha256").read_text(),
                                 hashlib.sha256((web / "addons.xml").read_bytes()).hexdigest())
            self.assertEqual(ET.parse(addon).getroot().get("version"), "22.0.5.6")
            (base / "portable_data/addons" / TURBO / "test.dll").write_bytes(b"bad")
            with self.assertRaises(RuntimeError):
                verify_install(base, archive)

    def test_stock_baseline_comparison(self):
        def read(digest, exact=False, size=61):
            return {"read_bytes": 180000,
                    "seek_after_eof": {"position": 100123, "read_bytes": 1234,
                                       "exact": True, "sha256": "correct"},
                    "seek_fresh": {"position": 100123, "read_bytes": size,
                                   "exact": exact, "sha256": digest}}
        result = compare_stock([read("bad-a"), read("bad-b")], read("bad-c"))
        self.assertFalse(result["seek_fresh"]["exact"])
        self.assertTrue(result["seek_fresh"]["nonrepeatable_wrong_payload_in_clean_stock"])
        with self.assertRaises(RuntimeError):
            compare_stock([read("bad-a"), read("bad-a")], read("bad-c"))
        with self.assertRaises(RuntimeError):
            compare_stock([read("bad-a"), read("bad-b")], read("bad-c", size=60))
        with self.assertRaises(RuntimeError):
            compare_stock([read("a", exact=True), read("a", exact=True)], read("b", exact=True))


if __name__ == "__main__":
    unittest.main()
